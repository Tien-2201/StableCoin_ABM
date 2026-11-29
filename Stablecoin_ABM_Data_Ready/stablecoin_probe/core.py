"""Tiện ích lõi: keccak/ABI, lưu raw có checksum, HTTP client có retry, JSON-RPC client."""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import requests
from Crypto.Hash import keccak

UTC = dt.timezone.utc


def iso(ts) -> str:
    return dt.datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------------- ABI
def keccak256(b: bytes) -> bytes:
    k = keccak.new(digest_bits=256)
    k.update(b)
    return k.digest()


def selector(sig: str) -> str:
    return keccak256(sig.encode()).hex()[:8]


def topic0(sig: str) -> str:
    return "0x" + keccak256(sig.encode()).hex()


def enc_arg(a) -> str:
    if isinstance(a, str):
        return a.lower().replace("0x", "").rjust(64, "0")
    return f"{a:064x}"


def calldata(sig: str, *args) -> str:
    return "0x" + selector(sig) + "".join(enc_arg(a) for a in args)


def _u(b: bytes) -> int:
    return int.from_bytes(b, "big")


def _s(b: bytes) -> int:
    v = _u(b)
    return v - (1 << 256) if v >= (1 << 255) else v


def decode_params(types: list[str], data: bytes) -> list:
    """Giải mã tham số ABI: address, uintN, intN, uint256[N], uint256[]."""
    out, head = [], 0

    def word(i, base=0):
        s = base + 32 * i
        w = data[s:s + 32]
        if len(w) != 32:
            raise ValueError("data ngắn hơn kỳ vọng")
        return w

    for t in types:
        if t.endswith("[]"):
            off = _u(word(head))
            n = _u(word(0, off))
            if n > 64:
                raise ValueError(f"mảng động quá dài: {n}")
            out.append([_u(word(1 + k, off)) for k in range(n)])
            head += 1
        elif t.endswith("]"):
            n = int(t[t.index("[") + 1:-1])
            out.append([_u(word(head + k)) for k in range(n)])
            head += n
        elif t == "address":
            out.append("0x" + word(head)[-20:].hex())
            head += 1
        elif t.startswith("int"):
            out.append(_s(word(head)))
            head += 1
        else:
            out.append(_u(word(head)))
            head += 1
    return out


def decode_string(hexstr: str) -> str:
    b = bytes.fromhex(hexstr[2:])
    if len(b) == 32:
        return b.rstrip(b"\x00").decode("utf-8", "replace")
    off = _u(b[0:32])
    n = _u(b[off:off + 32])
    return b[off + 32:off + 32 + n].decode("utf-8", "replace")


def build_event_catalog() -> dict:
    """Danh mục event Curve StableSwap (classic + NG). Dùng topic0 để nhận diện, KHÔNG đoán theo vị trí."""
    cat = {}

    def add(name, params):
        sig = f"{name}({','.join(t for _, t, _ in params)})"
        cat[topic0(sig)] = {"name": name, "sig": sig, "params": params}

    add("TokenExchange", [("buyer", "address", True), ("sold_id", "int128", False), ("tokens_sold", "uint256", False),
                          ("bought_id", "int128", False), ("tokens_bought", "uint256", False)])
    for arr in ("uint256[2]", "uint256[3]", "uint256[4]", "uint256[]"):
        add("AddLiquidity", [("provider", "address", True), ("token_amounts", arr, False), ("fees", arr, False),
                             ("invariant", "uint256", False), ("token_supply", "uint256", False)])
        add("RemoveLiquidity", [("provider", "address", True), ("token_amounts", arr, False), ("fees", arr, False),
                                ("token_supply", "uint256", False)])
        add("RemoveLiquidityImbalance", [("provider", "address", True), ("token_amounts", arr, False),
                                         ("fees", arr, False), ("invariant", "uint256", False),
                                         ("token_supply", "uint256", False)])
    add("RemoveLiquidityOne", [("provider", "address", True), ("token_amount", "uint256", False),
                               ("coin_amount", "uint256", False)])
    add("RemoveLiquidityOne", [("provider", "address", True), ("token_amount", "uint256", False),
                               ("coin_amount", "uint256", False), ("token_supply", "uint256", False)])
    add("RemoveLiquidityOne", [("provider", "address", True), ("token_id", "int128", False),
                               ("token_amount", "uint256", False), ("coin_amount", "uint256", False),
                               ("token_supply", "uint256", False)])
    return cat


KNOWN_NON_POOL_TOPICS = {  # NG pool đồng thời là LP token → có ERC20 Transfer/Approval; không phải sự kiện AMM
    topic0("Transfer(address,address,uint256)"): "ERC20 Transfer (LP mint/burn/chuyển, bỏ qua)",
    topic0("Approval(address,address,uint256)"): "ERC20 Approval (bỏ qua)",
}
SWAP_EVENTS = {"TokenExchange"}
LP_EVENTS = {"AddLiquidity", "RemoveLiquidity", "RemoveLiquidityOne", "RemoveLiquidityImbalance"}


def concentration(addrs: list) -> dict:
    """Độ tập trung của tác nhân (thông tin cho thiết kế agent ABM)."""
    from collections import Counter as _C
    c = _C(a.lower() for a in addrs)
    tot = sum(c.values()) or 1
    top = c.most_common(3)
    return {"unique": len(c), "top1_share": round(top[0][1] / tot, 4) if top else None,
            "top3_share": round(sum(x for _, x in top) / tot, 4) if top else None,
            "top3": [(a, n) for a, n in top]}


def decode_log(log: dict, catalog: dict):
    topics = log.get("topics") or []
    spec = catalog.get(topics[0]) if topics else None
    if spec is None:
        return None
    args, ti = {}, 1
    non_idx = [(n, t) for n, t, idx in spec["params"] if not idx]
    for n, t, idx in spec["params"]:
        if idx:
            args[n] = "0x" + topics[ti][-40:]
            ti += 1
    vals = decode_params([t for _, t in non_idx], bytes.fromhex(log["data"][2:]))
    for (n, _), v in zip(non_idx, vals):
        args[n] = v
    return {"event": spec["name"], "sig": spec["sig"], "args": args}


# ----------------------------------------------------------------------------- Raw store
class RawStore:
    def __init__(self, root, run_id):
        self.base = Path(root) / run_id
        self.dir = self.base / "raw"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.n = 0

    def save(self, name: str, obj) -> str:
        self.n += 1
        body = json.dumps(obj, ensure_ascii=False, default=str)
        env = {"name": name, "saved_at_utc": iso(time.time()),
               "sha256_of_data": hashlib.sha256(body.encode()).hexdigest(), "data": obj}
        text = json.dumps(env, ensure_ascii=False, default=str)
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:90]
        path = self.dir / f"{self.n:04d}_{safe}.json"
        if len(text) > 1_000_000:
            path = path.with_suffix(".json.gz")
            with gzip.open(path, "wt", encoding="utf-8") as f:
                f.write(text)
        else:
            path.write_text(text, encoding="utf-8")
        return str(path.relative_to(self.base))


# ----------------------------------------------------------------------------- HTTP
def _retry_wait(r, attempt):
    ra = r.headers.get("Retry-After", "")
    try:
        return min(float(ra), 30)
    except ValueError:
        return min(2 ** (attempt + 1) * 2, 30)


class Http:
    def __init__(self, store: RawStore, timeout=30):
        self.store, self.timeout = store, timeout
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "stablecoin-abm-data-probe/1.0"

    def get(self, name, url, params=None, headers=None, retries=3) -> dict:
        out = dict(ok=False, status=None, json=None, error=None, error_kind=None, elapsed=None,
                   rate_headers={}, raw=None, url=url)
        text_head = None
        for attempt in range(retries):
            t0 = time.time()
            try:
                r = self.s.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                out.update(error=f"{type(e).__name__}: {str(e)[:250]}", error_kind="network")
                if attempt == 0:
                    time.sleep(1)
                    continue
                break
            out["elapsed"] = round(time.time() - t0, 3)
            out["status"] = r.status_code
            out["rate_headers"] = {k: v for k, v in r.headers.items()
                                   if k.lower().startswith(("x-ratelimit", "retry-after", "ratelimit", "x-deny"))}
            text_head = r.text[:300]
            if r.status_code == 429 or r.status_code >= 500:
                out.update(error=f"HTTP {r.status_code}: {text_head}", error_kind="http")
                time.sleep(_retry_wait(r, attempt))
                continue
            if r.status_code != 200:
                out.update(error=f"HTTP {r.status_code}: {text_head}", error_kind="http")
                break
            try:
                out["json"] = r.json()
                out.update(ok=True, error=None, error_kind=None)
            except ValueError:
                out.update(error="Phản hồi 200 nhưng không phải JSON", error_kind="json")
            break
        out["raw"] = self.store.save(name, {"url": url, "params": params, "status": out["status"],
                                            "rate_headers": out["rate_headers"], "error": out["error"],
                                            "body": out["json"] if out["ok"] else text_head})
        return out


# ----------------------------------------------------------------------------- JSON-RPC
def _err_parts(err):
    """Lỗi JSON-RPC có thể là object {code,message} hoặc một chuỗi trần tuỳ nhà cung cấp."""
    if isinstance(err, dict):
        return err.get("code"), str(err.get("message", err))
    return None, str(err)


class RpcError(Exception):
    def __init__(self, code, message, method=""):
        super().__init__(f"[{code}] {message}")
        self.code, self.message, self.method = code, str(message), method


class RpcTransportError(Exception):
    pass


class Rpc:
    def __init__(self, url, store: RawStore, timeout=30):
        self.url, self.store, self.timeout = url, store, timeout
        self.host = urlparse(url).netloc  # không ghi path/key
        self.s = requests.Session()
        self.stats = Counter()
        self._blocks: dict = {}

    def call(self, method, params=None, save_as=None):
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}
        last = None
        for attempt in range(4):
            self.stats["calls"] += 1
            try:
                r = self.s.post(self.url, json=payload, timeout=self.timeout)
            except requests.RequestException as e:
                self.stats["network_error"] += 1
                raise RpcTransportError(f"network: {type(e).__name__}: {str(e)[:200]}") from e
            if r.status_code == 429 or r.status_code >= 500:
                self.stats[f"http_{r.status_code}"] += 1
                last = f"HTTP {r.status_code}"
                time.sleep(_retry_wait(r, attempt))
                continue
            if r.status_code != 200:
                # nhiều nhà cung cấp trả 4xx kèm JSON-RPC error (archive/range limit) → phân loại là RpcError, không phải lỗi mạng
                try:
                    b = r.json()
                    err = b.get("error") if isinstance(b, dict) else None
                except ValueError:
                    err = None
                if err:
                    code, msg = _err_parts(err)
                    raise RpcError(code, msg, method)
                raise RpcTransportError(f"HTTP {r.status_code}: {r.text[:200]}")
            try:
                body = r.json()
            except ValueError:
                raise RpcTransportError("phản hồi không phải JSON")
            if not isinstance(body, dict):
                raise RpcTransportError(f"phản hồi JSON không phải object: {str(body)[:100]}")
            err = body.get("error")
            if err:
                code, msg = _err_parts(err)
                if re.search(r"rate limit|too many requests|capacity", msg, re.I):
                    self.stats["rate_limited"] += 1
                    last = msg
                    time.sleep(min(2 ** (attempt + 1), 20))
                    continue
                raise RpcError(code, msg, method)
            if save_as:
                self.store.save(save_as, {"endpoint": self.host, "request": payload, "result": body.get("result")})
            return body.get("result")
        raise RpcTransportError(f"hết số lần thử: {last}")

    # --- helpers
    def eth_call(self, to, data, block="latest"):
        b = block if isinstance(block, str) else hex(block)
        return self.call("eth_call", [{"to": to, "data": data}, b])

    def get_block(self, n="latest"):
        key = n if isinstance(n, int) else None
        if key is not None and key in self._blocks:
            return self._blocks[key]
        raw = self.call("eth_getBlockByNumber", [n if isinstance(n, str) else hex(n), False])
        if raw is None:
            raise RpcError(None, f"block {n} không tồn tại", "eth_getBlockByNumber")
        blk = dict(number=int(raw["number"], 16), timestamp=int(raw["timestamp"], 16), hash=raw["hash"],
                   base_fee=int(raw["baseFeePerGas"], 16) if raw.get("baseFeePerGas") else None,
                   gas_used=int(raw["gasUsed"], 16), gas_limit=int(raw["gasLimit"], 16),
                   tx_count=len(raw.get("transactions", [])))
        if key is not None:
            self._blocks[key] = blk
        return blk

    def get_logs(self, address, topics, lo, hi):
        f = {"address": address, "fromBlock": hex(lo), "toBlock": hex(hi)}
        if topics:
            f["topics"] = topics
        return self.call("eth_getLogs", [f])

    def get_logs_adaptive(self, address, topics, lo, hi, span=2000, max_requests=600):
        """Chia nhỏ khoảng block khi nhà cung cấp giới hạn range/kết quả. Ghi lại span lớn nhất chạy được."""
        hint = getattr(self, "span_hint", None)  # nhớ span lớn nhất chạy được để khỏi dò lại ở mỗi chunk
        if hint:
            span = min(span, hint)
        limited = False
        logs, cur, reqs, best, errors = [], lo, 0, 0, []
        while cur <= hi and reqs < max_requests:
            end = min(cur + span - 1, hi)
            reqs += 1
            try:
                part = self.get_logs(address, topics, cur, end)
                logs.extend(part)
                best = max(best, end - cur + 1)
                cur = end + 1
            except RpcError as e:
                if span > 10 and re.search(r"range|limit|too many|exceed|more than|10000|timeout|response size", e.message, re.I):
                    errors.append(e.message[:150])
                    limited = True
                    span = max(span // 2, 10)
                else:
                    raise
        if cur <= hi:
            raise RpcError(None, f"vượt max_requests={max_requests} khi quét logs", "eth_getLogs")
        if limited:
            self.span_hint = max(best, 10)
        seen, uniq = set(), []
        for lg in logs:
            k = (lg["blockNumber"], lg["logIndex"])
            if k not in seen:
                seen.add(k)
                uniq.append(lg)
        uniq.sort(key=lambda x: (int(x["blockNumber"], 16), int(x["logIndex"], 16)))
        return uniq, {"requests": reqs, "largest_ok_span": best, "range_errors": errors[:3]}

    def block_at_or_before(self, ts):
        latest = self.get_block("latest")
        if ts >= latest["timestamp"]:
            return latest
        est = latest["number"] - int((latest["timestamp"] - ts) / 12)
        lo, hi = max(1, est - 3000), min(latest["number"], est + 3000)
        while lo > 1 and self.get_block(lo)["timestamp"] > ts:
            lo = max(1, lo - 6000)
        while hi < latest["number"] and self.get_block(hi)["timestamp"] <= ts:
            hi = min(latest["number"], hi + 6000)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.get_block(mid)["timestamp"] <= ts:
                lo = mid
            else:
                hi = mid
        return self.get_block(lo)

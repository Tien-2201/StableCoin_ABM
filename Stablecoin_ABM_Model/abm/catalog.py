"""Vietnamese scenario descriptions and metric definitions shared by the UI/reports."""
SCENARIOS = {
    "baseline": ("Cơ sở · không có cú sốc", "Quan sát hoạt động tự nhiên của tác tử trên cùng dữ liệu lịch sử."),
    "depeg_1pct": ("Mất peg nhẹ · 1%", "Giá coin chịu sốc giảm 1% so với giá lịch sử; LP và Holder tự phản ứng."),
    "depeg_5pct": ("Mất peg vừa · 5%", "Giá coin chịu sốc giảm 5%; theo dõi dòng vốn và phản ứng rút LP."),
    "depeg_10pct": ("Mất peg mạnh · 10%", "Giá coin chịu sốc giảm 10%; kiểm tra khả năng cân bằng giá của arbitrage."),
    "migration": ("Holder chuyển vốn", "Tăng áp lực rời coin chịu sốc, không áp đặt mất peg hay rút LP đồng loạt."),
    "lp_run_20pct": ("LP rút đồng loạt · 20%", "Mỗi LP rút 20% cổ phần đang sở hữu một lần tại thời điểm sốc."),
    "lp_run_50pct": ("LP rút đồng loạt · 50%", "Mỗi LP rút 50% cổ phần; quan sát pool mỏng hơn ảnh hưởng tới trượt giá."),
    "arb_strong": ("Arbitrage tăng cường · ×3", "Tăng trần cỡ lệnh arbitrage; vẫn bị giới hạn bởi vốn và lợi nhuận sau gas."),
    "arb_weak": ("Arbitrage suy giảm · ×0,1", "Giảm trần cỡ lệnh arbitrage trong thời gian sốc; theo dõi chênh giá còn lại."),
    "combined": ("Cú sốc kết hợp", "Mất peg 5%, LP rút 40%, áp lực chuyển vốn 0,6 và arbitrage ×0,25."),
    "custom": ("Kịch bản tùy chỉnh", "Bộ tham số được chỉnh trực tiếp từ kịch bản đã chọn."),
}


def scenario_label(name):
    return SCENARIOS.get(name, (name, ""))[0]


# key -> readable label, unit, explanation. Percentages stored as fractions in engine.
METRICS = {
    "pool_tvl_usd": ("Giá trị tài sản trong pool · TVL", "USD", "Tổng số dư token nhân giá ngoài thị trường. Có cả tác động giao dịch và tái định giá."),
    "net_capital_flow_usd": ("Dòng vốn ròng mỗi giờ · NCF", "USD", "Delta số dư token nhân giá tại giờ đó. Dương: vốn vào pool; âm: vốn ra. Không tính lãi/lỗ do tái định giá."),
    "cumulative_net_flow_usd": ("Dòng vốn ròng lũy kế · ΣNCF", "USD", "Tổng dòng vốn ròng kể từ đầu mô phỏng; không đồng nhất với thay đổi TVL."),
    "pool_imbalance": ("Mức mất cân bằng tài sản · I", "%", "0,5 × tổng |tỷ trọng token − 1/3|. Pool ba coin có I từ 0 đến 66,67%; dùng số lượng token, không dùng tỷ trọng USD."),
    "liquidity_depletion": ("Suy giảm thanh khoản · LD", "%", "1 − số dư hiện tại định giá theo giá đầu / TVL đầu. Dương: suy giảm; âm: pool tăng. Tách ảnh hưởng thay đổi giá ngoài."),
    "price_deviation": ("Lệch giá pool khỏi peg · PD", "%", "Max |giá pool USD − 1|. Giá pool dùng DAI bên ngoài làm neo, không phải giá oracle độc lập."),
    "relative_mispricing": ("Chênh giá pool với thị trường · MP", "%", "Max |giá pool / giá ngoài − 1|. Đây là chỉ số dùng kiểm tra phục hồi chênh giá."),
    "mean_slippage_bps": ("Trượt giá và phí swap · S", "bps", "Chi phí lệnh đã khớp so với giá biên, gồm phí pool; không gồm gas. 1 bps = 0,01%; giờ không có swap được ghi 0."),
    "lp_withdrawal_usd": ("Giá trị LP rút mỗi giờ · W", "USD", "Giá trị rút gộp trong giờ; token được chuyển vào ví LP, không bị xóa."),
    "lp_withdrawal_rate": ("Cổ phần LP đã rút lũy kế · W/S₀", "%", "Shares burn cộng dồn / shares đầu. Là tỷ lệ gộp, có thể vượt 100% nếu gửi lại rồi rút tiếp."),
    "arbitrage_volume_usd": ("Khối lượng arbitrage · V arb", "USD", "Giá trị đầu vào của chân giao dịch qua pool trong giờ; không cộng cả hai chân."),
    "arbitrage_profit_usd": ("Lợi nhuận arbitrage · Π arb", "USD", "Lợi nhuận vòng mua ngoài → swap pool → bán ngoài, sau phí pool và gas giả định."),
    "holder_trades": ("Giao dịch Holder · N H", "lệnh/giờ", "Số swap Holder đã thực hiện; không phải số ví on-chain quan sát được."),
    "arbitrage_trades": ("Giao dịch arbitrage · N arb", "lệnh/giờ", "Số vòng arbitrage thực hiện trong giờ, sau kiểm tra lợi nhuận và vốn."),
}

PARAMETERS = [
    ("Depeg", "Mất peg (%)", "Giảm giá so với giá lịch sử của coin chịu sốc; không thay toàn bộ chuỗi giá nền."),
    ("LP run", "Rút đồng loạt (%)", "Phần cổ phần mỗi LP rút đúng một lần tại giờ bắt đầu sốc. Sau đó LP vẫn có thể tự rút thêm."),
    ("Migration", "Áp lực chuyển vốn [0; 1]", "Mức phạt utility của coin chịu sốc; 0,8 không có nghĩa chắc chắn 80% vốn sẽ chuyển."),
    ("Arb multiplier", "Hệ số arbitrage (×)", "Nhân trần cỡ lệnh; ×3 không bảo đảm khối lượng hay lợi nhuận tăng đúng ba lần."),
    ("Shock step / duration", "Giờ bắt đầu / số giờ sốc", "Chỉ số giờ tính từ đầu mô phỏng. Sau plateau, depeg giảm dần theo hàm mũ."),
    ("Decay", "Hằng số suy giảm (giờ)", "Sau mỗi decay giờ của phần đuôi, cường độ depeg còn khoảng 36,8% mức trước đó."),
    ("Seed", "Hạt giống ngẫu nhiên", "Cùng seed và cấu hình tái lập cùng kết quả; tăng số lần lặp để khảo sát biến động."),
    ("A", "Hệ số khuếch đại StableSwap", "Lấy từ quan sát ban đầu. Theo code nguồn Ann = A × n; A lớn làm đường giá phẳng hơn quanh cân bằng."),
    ("Fee", "Phí giao dịch", "Lấy từ dữ liệu đầu, tính trên lượng token đầu ra; là tỷ lệ, ví dụ 0,00015 = 0,015%."),
    ("Recovery", "Thời gian phục hồi (giờ)", "Từ cuối plateau đến đầu chuỗi giờ có MP ≤ ngưỡng. Không đồng nghĩa thanh khoản đã quay lại."),
    ("Censored", "Chưa đủ bằng chứng phục hồi", "Không có đủ chuỗi giờ đạt ngưỡng trong thời gian quan sát; không được thay bằng 0 giờ."),
    ("pp / bps", "Điểm phần trăm / điểm cơ bản", "Từ 20% lên 25% là +5 điểm phần trăm (đpt). 100 bps = 1 điểm phần trăm."),
]

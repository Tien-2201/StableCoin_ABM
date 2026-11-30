"""Vietnamese scenario descriptions and metric definitions shared by the UI/reports."""
SCENARIOS = {
    "mild": ("Nhẹ", "Lo ngại quy đổi ngắn hạn. Một phần nhỏ LP rút và tiền giao dịch chậm về trong một giờ."),
    "moderate": ("Vừa", "Lo ngại kéo dài một ngày. Nhiều LP rút, hạn mức ngoài giảm và tiền giao dịch chờ ba giờ."),
    "severe": ("Cú sốc mạnh", "Sự cố kiểu SVB. LP rút mạnh, khả năng giao dịch ngoài giảm và tiền giao dịch chờ sáu giờ."),
}


def scenario_label(name):
    return SCENARIOS.get(name, (name, ""))[0]


# key -> readable label, unit, explanation. Percentages stored as fractions in engine.
METRICS = {
    "confidence": ("Niềm tin tính toán theo coin · C", "[0;1]", "Chỉ số tổng hợp lệch peg, tỷ trọng token dư thừa, mất thanh khoản và khả năng giao dịch ngoài; có độ trễ. Chung một công thức cho ba mức sốc; không gán trước C theo kịch bản, không phải tâm lý quan sát hay xác suất vỡ nợ."),
    "external_capacity_usd": ("Hạn mức giao dịch ngoài", "USD/giờ", "Ngân sách turnover chung của cả nhóm arbitrage; cộng cả chân mua và bán. Không phải khối lượng một chiều."),
    "arb_pending_usd": ("Vốn chờ thanh toán", "USD", "Khoản phải thu từ lệnh bán ngoài đã khớp, chưa về tiền; không được dùng lại trước giờ đáo hạn."),
    "arb_gap_reduction_bps": ("Giảm chênh giá do arbitrage", "bps/giờ", "Chênh giá lớn nhất với giá ngoài ngay trước trừ ngay sau nhóm arbitrage. Dương là thu hẹp, âm là tăng. Không phải tác động cân bằng dài hạn."),
    "pool_tvl_usd": ("Giá trị tài sản trong pool · TVL", "USD", "Tổng số dư token nhân giá ngoài thị trường. Có cả tác động giao dịch và tái định giá."),
    "net_capital_flow_usd": ("Dòng vốn ròng mỗi giờ · NCF", "USD", "Delta số dư token nhân giá tại giờ đó. Dương: vốn vào pool; âm: vốn ra. Không tính lãi/lỗ do tái định giá."),
    "cumulative_net_flow_usd": ("Dòng vốn ròng lũy kế · ΣNCF", "USD", "Tổng dòng vốn ròng kể từ đầu mô phỏng; không đồng nhất với thay đổi TVL."),
    "pool_imbalance": ("Mức mất cân bằng tài sản · I", "%", "0,5 × tổng |tỷ trọng token − 1/3|. Pool ba coin có I từ 0 đến 66,67%; dùng số lượng token, không dùng tỷ trọng USD."),
    "liquidity_depletion": ("Suy giảm thanh khoản · LD", "%", "1 − số dư hiện tại định giá theo giá đầu / TVL đầu. Dương: suy giảm; âm: pool tăng. Tách ảnh hưởng thay đổi giá ngoài."),
    "price_deviation": ("Lệch giá pool khỏi peg · PD", "%", "Max |giá pool USD − 1|. Mỗi coin dùng hai báo giá quy đổi đối xứng theo giá ngoài lịch sử. Không phải oracle USD độc lập."),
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
    ("Shock pool price", "Giá USDC mục tiêu cuối giai đoạn tăng sốc (USD)", "Giờ 0 lấy giá gốc. Lượng bán qua StableSwap tăng áp lực trong các giờ đầu; sau giai đoạn này giá diễn biến theo các tác tử."),
    ("LP run", "Rút đồng loạt (%)", "Phần cổ phần mỗi LP rút đúng một lần tại giờ bắt đầu sốc. Sau đó LP vẫn có thể tự rút thêm."),
    ("Confidence", "Chỉ số niềm tin tính toán [0;1]", "Bắt đầu từ 1 cho cả ba coin. Mỗi giờ tính mục tiêu từ giá, tồn kho, thanh khoản và điều kiện ngoài trước quyết định tác tử; không có kịch bản niềm tin riêng."),
    ("Arb multiplier", "Hệ số arbitrage (×)", "Nhân trần cỡ lệnh; ×3 không bảo đảm khối lượng hay lợi nhuận tăng đúng ba lần."),
    ("Duration", "Thời gian điều kiện bất lợi", "Trong thời gian này hạn chế thị trường và độ trễ được duy trì. Sau đó venue bình thường trở lại; niềm tin vẫn tính từ trạng thái pool, không đặt lại giá hoặc niềm tin."),
    ("Confidence recovery", "Hằng số thời gian niềm tin", "Mặc định 24 giờ: sau 24 giờ khép khoảng 63% chênh lệch với mục tiêu nếu không có tác động giá mới; không phải bắt buộc giá phục hồi sau 24 giờ."),
    ("External access", "Khả năng tiếp cận thị trường ngoài", "Nhân hạn mức turnover theo giờ; 0 là không khớp arbitrage với venue ngoài, không phải tuyên bố mọi sàn đều ngừng giao dịch."),
    ("Settlement", "Độ trễ tiền về · giờ", "Lệnh bán đã khớp nhưng tiền bị giữ đến hạn. Không giả lập đầy đủ đổi trả với tổ chức phát hành."),
    ("Seed", "Hạt giống ngẫu nhiên", "Cùng seed và cấu hình tái lập cùng kết quả; tăng số lần lặp để khảo sát biến động."),
    ("A", "Hệ số khuếch đại StableSwap", "Lấy từ quan sát ban đầu. Theo code nguồn Ann = A × n; A lớn làm đường giá phẳng hơn quanh cân bằng."),
    ("Fee", "Phí giao dịch", "Lấy từ dữ liệu đầu, tính trên lượng token đầu ra; là tỷ lệ, ví dụ 0,00015 = 0,015%."),
    ("Recovery", "Thời gian phục hồi (giờ)", "Từ lần mất peg đầu đến giai đoạn cuối cùng trong vùng 1 USD ± tolerance, giữ ít nhất H giờ đến giờ 240. Không đồng nghĩa thanh khoản đã quay lại."),
    ("Censored", "Chưa đủ bằng chứng phục hồi", "Không có đủ chuỗi giờ đạt ngưỡng trong thời gian quan sát; không được thay bằng 0 giờ."),
    ("pp / bps", "Điểm phần trăm / điểm cơ bản", "Từ 20% lên 25% là +5 điểm phần trăm (đpt). 100 bps = 1 điểm phần trăm."),
]

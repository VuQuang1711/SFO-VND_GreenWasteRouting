# 🚛 GreenWaste Route : Urban Waste Collection Routing Optimization Using Hybrid SFO-VND

> **Đơn vị đào tạo:** Trường Đại học Công Thương Thành phố Hồ Chí Minh (HUIT)  
> **Khoa/Ngành:** Ngành Khoa học Dữ liệu  
> **Đề tài Nghiên cứu Khoa học Sinh viên**  
> **Tên đề tài:** Tối ưu hóa lộ trình thu gom rác thải đô thị nhằm giảm chi phí và phát thải carbon bằng thuật toán Sailfish Optimizer lai Variable Neighborhood Descent.  
> **Phạm vi ứng dụng:** Case study tại Phường Tây Thạnh, Quận Tân Phú, TP. Hồ Chí Minh.

---
## 👤 THÀNH VIÊN THỰC HIỆN (HUIT)
* **Vũ Thế Quang** *(Nhóm trưởng)*
* **Nguyễn Ngọc Thảo Hiền**
* **Lê Nguyễn Tâm Đức**

---
## 📌 1. Giới thiệu tổng quan (Overview)

Thu gom rác thải sinh hoạt đô thị là bài toán thực tiễn quan trọng diễn ra hằng ngày. Việc quy hoạch lộ trình xe thu gom chưa tối ưu dẫn đến quãng đường di chuyển kéo dài, gia tăng chi phí nhiên liệu và phát thải khí nhà kính ($\text{CO}_2$).

Dự án này nghiên cứu và phát triển mô hình định tuyến phương tiện có ràng buộc tải trọng xanh (**Green Capacitated Vehicle Routing Problem - GCVRP**), kết hợp:
* **Thuật toán tối ưu toàn cục:** **Sailfish Optimizer (SFO)** trên không gian số thực liên tục.
* **Cơ chế mã hóa/giải mã:** **Random-Key Encoding + Split Decoder** có xét tải trọng động.
* **Thuật toán tìm kiếm cục bộ:** **Variable Neighborhood Descent (VND)** với 3 cấu trúc lân cận: **2-opt**, **Relocate** và **Swap**.
* **Mô hình môi trường:** Ước tính lượng phát thải $\text{CO}_2$ theo tải trọng rác tích lũy trên từng cung đường (dựa trên mô hình tiêu thụ nhiên liệu MEET / chuẩn ISO 14064).
* **Ứng dụng Web:** Trực quan hóa lộ trình trên mạng đường thực tế từ **OpenStreetMap (OSMnx)** và đối chứng Before/After minh bạch.

---

## 🌟 2. Các tính năng cốt lõi (Key Features)

- [x] **Trích xuất mạng đường thực tế:** Tích hợp thư viện `OSMnx` & `NetworkX` để lập bản đồ giao thông thực tế cấp phường, tính ma trận khoảng cách đường bộ chính xác (không dùng đường chim bay).
- [x] **Lõi thuật toán lai SFO-VND:**
  - SFO khám phá đa dạng các vùng nghiệm trên miền liên tục.
  - Bộ giải mã Random-Key + Split đảm bảo nghiệm sinh ra luôn hợp lệ về tải trọng ($Q_{\max}$) và số xe ($K$).
  - VND khai thác sâu để gỡ đường cắt chéo (2-opt), chuyển điểm (Relocate) và tráo đổi điểm giữa các xe (Swap).
- [x] **Đánh giá môi trường động:** Tính toán chi phí và lượng $\text{CO}_2$ dựa trên tải trọng xe tăng dần sau mỗi điểm thu gom.
- [x] **Thực nghiệm Benchmark CVRPLIB chuẩn quốc tế:** Đối chiếu chất lượng với Best Known Solutions (BKS), Google OR-Tools, GA và mô hình quy hoạch nguyên MILP trên các bộ chuẩn: `E-n33-k4`, `B-n50-k7`, `E-n51-k5`, `A-n53-k7`, `A-n60-k9`, `E-n76-k7`.
- [x] **GreenWaste Route Dashboard:** Giao diện Web hiển thị bản đồ đa màu cho từng xe, bảng kê chi tiết lộ trình, phân tích kịch bản phát sinh (**What-if**) và biểu đồ hội tụ trực quan (**Live Convergence Curve**).

---

## 🔄 3. Quy trình xử lý của hệ thống (Pipeline)

```text
[Dữ liệu OSMnx & Collection Points] 
           │
           ▼
[Tính Ma trận khoảng cách đường bộ] 
           │
           ▼
[Quần thể SFO (Vector số thực liên tục)] 
           │
           ▼
[Bộ giải mã Random-Key + Split Decoder] ──► Tuyến xe hợp lệ (Feasible Routes)
           │
           ▼
[Hàm đánh giá Fitness: Chi phí + CO2 động + Phạt]
           │
           ▼
[Tinh chỉnh cục bộ VND (2-opt ➔ Relocate ➔ Swap)] ──► Cập nhật nghiệm ưu tú
           │
           ▼
[Kiểm tra điều kiện dừng (Max Iterations / Time)]
           │
           ▼
[Giao diện Web: Bản đồ đường thực + Dashboard Before/After]
```

---

## 📂 4. Cấu trúc thư mục chuẩn hóa (Standardized Repository Structure)

Dự án được chuẩn hóa cấu trúc theo Quy chuẩn Step 2 (phân định minh bạch giữa dữ liệu gốc `raw` và dữ liệu xử lý `processed`):

```text
SFO-VND_GreenWasteRouting/
├── data/
│   ├── benchmarks/
│   │   └── raw/               # 6 bộ dữ liệu chuẩn CVRPLIB (.vrp, .sol)
│   ├── toy/                   # Instance kiểm thử nhỏ 12 điểm (tính tay & test biên)
│   │   ├── toy_12_points.csv
│   │   ├── toy_instance.json
│   │   └── toy_feasible_routes.json
│   └── ward/
│       ├── raw/               # Ranh giới GIS WGS84, mạng đường gốc road_network.graphml
│       └── processed/         # 50 điểm thu gom, depot, vehicles, ma trận Dijkstra, scenario, feasible witness
├── src/
│   ├── algorithms/
│   │   ├── sfo.py             # Lõi thuật toán Sailfish Optimizer
│   │   ├── vnd.py             # 3 toán tử: 2-opt, Relocate, Swap
│   │   └── hybrid_sfo_vnd.py  # Thuật toán lai hoàn chỉnh SFO-VND
│   ├── core/
│   │   ├── cvrplib_loader.py  # Bộ nạp CVRPLIB chuẩn quốc tế dùng vrplib
│   │   ├── data_loader.py     # Bộ nạp dữ liệu định tuyến phòng thủ
│   │   ├── decoder.py         # Bộ giải mã Random-Key + Split Decoder
│   │   ├── evaluator.py       # Hàm tính Fitness, Nhiên liệu & Phát thải CO2 (MEET/ISO 14064)
│   │   └── validator.py       # Kiểm tra 4 điều kiện cứng của nghiệm
│   ├── map/
│   │   ├── extract_map.py     # Trích xuất ranh giới, đồ thị có hướng, snap và Dijkstra
│   │   └── route_mapper.py    # Ánh xạ tọa độ và vẽ tuyến lên Folium/Leaflet
│   └── baselines/
│       ├── greedy_baseline.py # Phương án Before (Nearest Neighbor)
│       └── ga_baseline.py     # Giải thuật Di truyền (GA) đối chứng
├── web/                       # Ứng dụng Web Demo
│   ├── static/                # CSS, JS, Icon
│   └── templates/             # Giao diện HTML bản đồ
├── tests/                     # Bộ kiểm thử tự động (57/57 tests PASS)
│   ├── test_loader.py         # Kiểm tra nạp 6 bộ benchmark CVRPLIB
│   ├── test_toy_instance.py   # Kiểm tra 8 ca biên cho instance nhỏ
│   ├── validate_dataset.py    # Kiểm định 7 Suite chất lượng dữ liệu
│   └── test_core_and_algorithms.py
├── docs/                      # Tài liệu và báo cáo toàn diện (Đã chuẩn hóa)
│   ├── README.md              # Cổng tra cứu tài liệu trung tâm (Master Portal)
│   ├── reports/               # Báo cáo chính thức, nghiệm thu & cơ sở địa lý
│   │   ├── step2_official_report.md   # Báo cáo tổng thể nộp GVHD (10 mục chuẩn)
│   │   ├── step2_executive_summary.md # Biên bản nghiệm thu nội bộ Step 2
│   │   ├── feasibility_report.md      # Báo cáo khả thi & theo dõi R1–R8
│   │   ├── ward_selection.md          # Cơ sở chọn địa bàn Tây Thạnh & ranh giới GIS
│   │   └── data_dictionary.md         # Từ điển dữ liệu chuẩn & xuất xứ
│   ├── step2_outputs/         # 6 Báo cáo kết quả đầu ra chuyên sâu Step 2
│   │   ├── 01_cvrplib_benchmark.md    # Kết quả 1: Benchmark CVRPLIB
│   │   ├── 02_toy_instance.md         # Kết quả 2: Toy instance 12 điểm
│   │   ├── 03_tay_thanh_case_study.md # Kết quả 3: Case study Tây Thạnh 50 điểm
│   │   ├── 04_dijkstra_matrix.md      # Kết quả 4: Ma trận khoảng cách có hướng
│   │   ├── 05_feasible_witness.md     # Kết quả 5: Minh chứng phân tuyến khả thi
│   │   └── 06_quality_validation.md   # Kết quả 6: Kiểm định chất lượng dữ liệu
│   ├── guides/                # Cẩm nang thực hành, kiểm thử & bảo vệ đồ án
│   │   ├── step2_test_guide.md        # Hướng dẫn tự kiểm tra từng bước CLI
│   │   ├── theory_and_defense_guide.md# Cẩm nang lý thuyết & thuyết trình bảo vệ
│   │   └── scientific_rationale.md    # Cẩm nang giải trình khoa học "Tại sao làm vậy"
│   └── architecture/          # Kiến trúc hệ thống & Lộ trình triển khai Step 3
│       └── system_architecture.md     # Sơ đồ phân tầng, luồng tối ưu & roadmap Step 3
├── results/                   # Bằng chứng kết quả & kiểm tra
│   ├── figures/               # map_boundary.png, map.png, toy_hand_calculation.png
│   ├── logs/                  # validation_report.log
│   └── benchmark_metadata.csv # Bảng metadata 6 bộ CVRPLIB
├── requirements.txt           # Danh sách thư viện Python thực tế
├── .gitignore
└── README.md
```

---

## 👥 5. Thành viên nhóm nghiên cứu (Team Members)

| STT | Họ và tên | Ngành | Vai trò & Trách nhiệm chính trong Step 2 |
| :---: | :--- | :---: | :--- |
| 1 | **Vũ Thế Quang** *(Nhóm trưởng)* | Khoa Học Dữ Liệu | Khóa schema, kịch bản $K-Q-\text{demand}$; tạo validator tự động, feasible witness; theo dõi R1–R8. |
| 2 | **Lê Nguyễn Tâm Đức** | Khoa Học Dữ Liệu | Xác định phường nghiên cứu, trích xuất ranh giới GIS OSMnx, xử lý đồ thị có hướng và tính ma trận khoảng cách Dijkstra. |
| 3 | **Nguyễn Ngọc Thảo Hiền** | Khoa Học Dữ Liệu | Tải và kiểm tra 6 bộ benchmark CVRPLIB, lập bảng metadata và xây dựng bộ kiểm thử nạp benchmark `test_loader.py`. |

---

## 🛠️ 6. Khóa đầu vào Step 2 sang Step 3 (Input Data Contract & Lock)

* **Mã commit khóa dữ liệu đầu vào Step 2:** `fc4f074` (`chinh sua file theo gop y cua thay` — hoàn thiện Strict Validation, xóa bỏ `dropna()`, xóa cắt giảm demand và xóa hoàn toàn Haversine fallback).
* **Tệp metadata khóa đầu vào & hash kiểm chứng:** `results/step3/step2_input_lock.json`.
* **Môi trường phát triển chuẩn:** Windows 11 64-bit, Python 3.13, `osmnx 2.1.1`, `vrplib 2.2.0`, `networkx 3.6.1`, `geopandas 1.2.0`, `pandas 3.0.3`, `numpy 2.4.5`, `pytest 9.0.3`.

| Bộ dữ liệu khóa | Đường dẫn chuẩn | Quy mô & Cấu hình | Đơn vị gốc |
| :--- | :--- | :--- | :--- |
| **Toy Instance** | `data/toy/toy_12_points.csv`, `toy_instance.json`, `toy_feasible_routes.json` | $n = 12$ khách + 1 Depot (`ID=0`), $K = 3, Q = 200\text{ kg}$, $\sum q_i = 420\text{ kg}$ | Khoảng cách: `m`, Tải trọng: `kg` |
| **Case Study Phường Tây Thạnh** | `data/ward/processed/collection_points.csv`, `distance_matrix.csv`, `scenario.json`, `feasible_routes.json` | $n = 50$ khách + 1 Depot (`ID=0`), $K = 4, Q = 1.500\text{ kg}$, $\sum q_i = 3.345\text{ kg}$, ma trận có hướng $51 \times 51$ (SCC 868 nút) | Khoảng cách: `m`, Tải trọng: `kg`, Nhiên liệu: `L`, Chi phí: `VND`, Phát thải: `kg CO2` |
| **Benchmark CVRPLIB** | `data/benchmarks/raw/*.vrp`, `*.sol`, `results/benchmark_metadata.csv` | 6 bộ: `E-n33-k4`, `B-n50-k7`, `E-n51-k5`, `A-n53-k7`, `A-n60-k9`, `E-n76-k7` | Khoảng cách nguyên chuẩn TSPLIB `EUC_2D` (`nint`) — tách biệt hoàn toàn với $\text{CO}_2$ |

---

## 🧪 7. Cài đặt và Chạy kiểm thử (Quickstart)

```bash
# 1. Cài đặt các thư viện phụ thuộc đã khóa phiên bản
py -m pip install -r requirements.txt

# 2. Chạy bộ kiểm định chất lượng dữ liệu 30/30 tiêu chí Step 2
py tests/validate_dataset.py

# 3. Xuất nghiệm cơ sở Greedy Baseline & log trace Step 3 (Toy + CVRPLIB + Tây Thạnh)
py src/core/run_step3_quang.py

# 4. Chạy toàn bộ các bài kiểm thử tự động Pytest (Step 2 + Step 3)
py -m pytest tests/ -v
```

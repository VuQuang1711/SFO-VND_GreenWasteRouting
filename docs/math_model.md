# Mô hình Toán học & Biểu diễn Nghiệm (Step 3 — `docs/math_model.md`)

**Đề tài:** Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO–VND (*Green Waste Routing*)  
**Địa bàn case study:** Phường Tây Thạnh, Quận Tân Phú, TP.HCM  
**Mốc dữ liệu đầu vào:** `step2-locked` (commit `fc4f074`)

---

## 1. Bảng ký hiệu và đơn vị thống nhất

| Ký hiệu | Ý nghĩa | Đơn vị | Ghi chú |
| :--- | :--- | :---: | :--- |
| $N = \{1, \dots, n\}$ | Tập các điểm thu gom rác | — | Toy: $n = 12$; Tây Thạnh: $n = 50$ |
| $0$ | Trạm tập kết / Depot | — | Điểm xuất phát và kết thúc bắt buộc |
| $q_i$ | Khối lượng rác phát sinh tại điểm $i$ | `kg` | $q_0 = 0$; $0 < q_i \le Q$ |
| $K$ | Tổng số xe khả dụng trong đội xe | xe | Toy: $K = 3$; Tây Thạnh: $K = 4$ |
| $K_{\text{active}}$ | Số xe thực sự có phục vụ khách hàng | xe | Tuyến `[0, 0]` là xe dự phòng (`standby`), không tính vào $K_{\text{active}}$ |
| $Q$ | Tải trọng tối đa mỗi xe (đồng nhất) | `kg` | Toy: $Q = 200$; Tây Thạnh: $Q = 1{,}500$ |
| $d_{ij}$ | Khoảng cách đường bộ có hướng từ $i$ đến $j$ | `m` (phường) / `nint` (CVRPLIB) | Có thể bất đối xứng: $d_{ij} \ne d_{ji}$ |
| $R = \{r_1, \dots, r_K\}$ | Nghiệm định tuyến (tập tuyến các xe) | — | Mỗi tuyến hoạt động: $r_k = (0, v_1, \dots, v_m, 0)$ |
| $L_{ij}^k$ | Tải trọng rác tích lũy xe $k$ đang chở trên cạnh $(i, j)$ | `kg` | Xuất phát từ depot: $L = 0$; qua điểm $i$ cộng thêm $q_i$ |
| $\rho_0$ | Định mức nhiên liệu khi xe chạy rỗng | `L/km` | Giá trị tham khảo giả định: `0.12 L/km` |
| $\beta$ | Hệ số gia tăng nhiên liệu theo tải trọng | `L/(km·kg)` | Giá trị tham khảo giả định: `0.00004 L/(km·kg)` |
| $EF$ | Hệ số phát thải CO₂ ước tính của dầu Diesel | `kg CO₂/L` | Giá trị tham khảo giả định: `2.68 kg CO₂/L` |
| $p_f$ | Đơn giá nhiên liệu dầu Diesel | `VND/L` | Giá trị tham khảo giả định: `22,500 VND/L` |
| $c_{\text{fixed}}$ | Chi phí cố định cho mỗi xe hoạt động | `VND/xe` | `50,000 VND/xe` (không tính xe standby `[0, 0]`) |
| $\lambda$ | Trọng số chuẩn hóa hàm mục tiêu vô hướng | — | Khóa cố định $\lambda = 0.5$ cho case study |
| $C_{\text{ref}}, E_{\text{ref}}$ | Mốc tham chiếu chi phí và CO₂ cố định | `VND`, `kg CO₂` | Tính từ nghiệm Greedy Tây Thạnh (`K_active = 3`) |

---

## 2. Bài toán, Giả định cấp trường & Phân biệt khái niệm

### 2.1. Phát biểu bài toán
Cho một trạm tập kết $0$, tập $n$ điểm thu gom $N = \{1, \dots, n\}$ với lượng rác $q_i$ (kg), đội xe đồng nhất gồm $K$ xe có sức chứa $Q$ (kg/xe) và ma trận khoảng cách đường bộ có hướng $d_{ij}$ (m). Cần tìm tập tuyến $R$ sao cho mỗi điểm thu gom được phục vụ **đúng một lần**, mọi xe hoạt động đều bắt đầu và kết thúc tại trạm $0$, tổng lượng rác trên mỗi tuyến không vượt quá $Q$, số xe hoạt động $K_{\text{active}} \le K$, và tối ưu hàm mục tiêu đã khóa.

### 2.2. Các giả định khóa ở Step 3
1. **Một Depot duy nhất** (ID `0`).
2. **Đội xe đồng nhất** trong cùng một kịch bản (cùng sức chứa $Q$).
3. **Tối đa 1 chuyến/xe** trong một ca thu gom.
4. **Không chia nhỏ điểm thu gom** (*no split customer*): mỗi điểm gom trọn 1 lần; nếu $q_i > Q$ thì báo lỗi bất khả thi thay vì tự cắt giảm `demand`.
5. **Chưa xét khung thời gian (time windows)** và **ùn tắc động theo giờ** ở Step 3.
6. **Phân biệt `K` và `K_active`:** Tuyến `[0, 0]` là xe dự phòng (`standby`), không tính vào `K_active` và không chịu chi phí cố định $c_{\text{fixed}}$.
7. **Phân biệt nghiệm hợp lệ và nghiệm tối ưu:** Step 3 ưu tiên tính đúng và kiểm chứng độc lập trước khi chạy metaheuristic tối ưu ở Step 4.
8. **Mô hình CO₂ ước tính:** Hệ số nhiên liệu/CO₂ là thông số tham khảo cho mô hình tuyến tính giản lược phụ thuộc tải trọng, **không** tự nhận là toàn bộ mô hình MEET đầy đủ hay chứng nhận kiểm kê ISO 14064 từ dữ liệu đo trực tiếp.

---

## 3. Các ràng buộc cứng (Hard Constraints)

1. **Phục vụ đúng một lần (Coverage & Uniqueness):** Mỗi khách hàng $i \in N$ thuộc đúng một tuyến của đúng một xe (không bỏ sót, không trùng lặp, không có ID lạ):
   $$\sum_{k=1}^{K} z_{ik} = 1 \quad (\forall i \in N)$$
2. **Giới hạn tải trọng (Capacity):** Tổng lượng rác gom trên mỗi xe $k$ không vượt quá $Q$:
   $$\sum_{i \in N} q_i z_{ik} \le Q \quad (k = 1, \dots, K)$$
3. **Ràng buộc đóng/mở Depot:** Mọi tuyến hoạt động bắt đầu và kết thúc tại Depot `0`; không có `0` nằm giữa tuyến; không có chu trình phụ tách rời Depot.
4. **Giới hạn đội xe & Ma trận khoảng cách có hướng:** $K_{\text{active}} \le K$; ma trận vuông $N \times N$ hữu hạn theo đúng chiều di chuyển $d(u, v) < \infty$, không âm, đường chéo chính $d(i, i) = 0$, **không** đòi hỏi đối xứng.
5. **Bất khả thi trung thực (No Silent Data Mutation):** Khi không thể phân tuyến trong giới hạn $K$ hoặc gặp dữ liệu lỗi, hệ thống trả `INFEASIBLE` / `is_valid = False` kèm mã lỗi và `fitness = +∞`.

---

## 4. Hai chế độ đánh giá tách biệt (`src/core/evaluator.py`)

| Tiêu chí | Chế độ A — Benchmark CVRPLIB (`benchmark_mode=True`) | Chế độ B — Phường Tây Thạnh (`benchmark_mode=False`) |
| :--- | :--- | :--- |
| Đầu vào khoảng cách | Ma trận `EUC_2D` làm tròn nguyên `nint` | Ma trận đường ô tô có hướng OSMnx (`distance_unit='m'`, chia `1000` sang `km`) |
| Hàm mục tiêu | $F_{\text{CVRPLIB}}(R) = \sum_{r \in R} \sum_{(i,j) \in r} d_{ij}$ | $F_{\text{ward}}(R) = \lambda \frac{C(R)}{C_{\text{ref}}} + (1 - \lambda) \frac{E(R)}{E_{\text{ref}}}$ |
| Nhiên liệu / CO₂ / Chi phí | Không tính (`0.0`) | Có tính theo tải trọng tích lũy $L_{ij}^k$ |
| Xử lý nghiệm lỗi | `RouteValidator` từ chối $\rightarrow$ `fitness = +∞` | `RouteValidator` từ chối $\rightarrow$ `fitness = +∞` |
| Đối chiếu | BKS `.sol` công bố | Nghiệm Greedy cơ sở (`C_ref`, `E_ref`) & bảng tính tay |

---

## 5. Mô hình Nhiên liệu tuyến tính giản lược, CO₂ ước tính & Hàm chuẩn hóa

- **Nhiên liệu tiêu thụ trên cạnh $(i, j)$ (đơn vị `L`):**
  $$\text{Fuel}_{ij}^{k} = \frac{d_{ij}}{1000}\left(\rho_0 + \beta \cdot L_{ij}^{k}\right)$$
- **CO₂ ước tính (đơn vị `kg CO₂`):**
  $$E(R) = EF \cdot \sum_{k} \sum_{(i,j) \in r_k} \text{Fuel}_{ij}^{k}$$
- **Tổng chi phí vận hành (đơn vị `VND`):** *(loại bỏ $c_{\text{hour}} \cdot T(R)$ do chưa có dữ liệu vận tốc giao thông thực tế)*
  $$C(R) = p_f \cdot \sum_{k} \sum_{(i,j) \in r_k} \text{Fuel}_{ij}^{k} + c_{\text{fixed}} \cdot K_{\text{active}}$$
- **Hàm mục tiêu vô hướng chuẩn hóa (khóa $\lambda = 0.5$):**
  $$F_{\text{ward}}(R) = \lambda \cdot \frac{C(R)}{C_{\text{ref}}} + (1 - \lambda) \cdot \frac{E(R)}{E_{\text{ref}}}$$
  Kiểm tra thứ nguyên: `(L/km) × km = L`; `L × (kg CO₂/L) = kg CO₂`; `L × (VND/L) = VND`; `C/C_ref` và `E/E_ref` không thứ nguyên nên cộng tuyến tính hợp lệ.

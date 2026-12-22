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

### 2.3. Ví dụ minh họa biểu diễn nghiệm (Phân biệt `K` và `K_active`)
Xét nghiệm chứng khả thi tại Phường Tây Thạnh (`feasible_routes.json`, đội xe khả dụng $K = 4$, $Q = 1{,}500\text{ kg}$):
- `r_1 = [0, 1, 2, ..., 21, 0]` (21 khách hàng, tải `1,475.0 kg`, tuyến hoạt động)
- `r_2 = [0, 22, 23, ..., 44, 0]` (23 khách hàng, tải `1,475.0 kg`, tuyến hoạt động)
- `r_3 = [0, 45, 46, 47, 48, 49, 50, 0]` (6 khách hàng, tải `395.0 kg`, tuyến hoạt động)
- `r_4 = [0, 0]` (0 khách hàng, tải `0.0 kg`, xe dự phòng `standby`)

Khi đó: tổng số xe khả dụng là $K = 4$, nhưng số xe thực sự xuất bến là $K_{\text{active}} = 3$ và số xe dự phòng tại bãi là $K_{\text{standby}} = 1$. Chỉ $K_{\text{active}} = 3$ xe hoạt động chịu chi phí cố định $c_{\text{fixed}}$.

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
  Mốc tham chiếu khóa cố định từ nghiệm cơ sở Greedy Tây Thạnh (`K_active = 3`): $C_{\text{ref}} = 235{,}921.57\text{ VND}$, $E_{\text{ref}} = 10.234213\text{ kg CO}_2$ $\Rightarrow F_{\text{ward}}(R_{\text{Greedy}}) = 1.000000$.

---

## 6. Phân tích bản chất đánh đổi giữa Chi phí $C(R)$ và Phát thải $E(R)$

Gọi $\text{Fuel}(R) = \sum_{k=1}^{K_{\text{active}}} \sum_{(i,j) \in r_k} \text{Fuel}_{ij}^{k}$ là tổng nhiên liệu tiêu thụ toàn đội xe. Ta có:
$$E(R) = EF \cdot \text{Fuel}(R), \qquad C(R) = p_f \cdot \text{Fuel}(R) + c_{\text{fixed}} \cdot K_{\text{active}} = \frac{p_f}{EF}\, E(R) + c_{\text{fixed}} \cdot K_{\text{active}}$$

Từ biểu thức trên rút ra hai hệ quả học thuật quan trọng:
1. **Khi số xe hoạt động $K_{\text{active}}$ cố định:** Phần chi phí nhiên liệu biến đổi $p_f \cdot \text{Fuel}(R)$ và phát thải $E(R) = EF \cdot \text{Fuel}(R)$ **đồng biến tuyến tính tuyệt đối** theo tỷ số hằng định $p_f / EF = 22{,}500 / 2.68 \approx 8{,}395.52\text{ VND/kg CO}_2$. Do đó, giữa các nghiệm có cùng $K_{\text{active}}$, giảm nhiên liệu sẽ đồng thời làm giảm cả $C(R)$ lẫn $E(R)$ (không có mâu thuẫn nội tại giữa tiền dầu và CO₂).
2. **Khi số xe hoạt động $K_{\text{active}}$ thay đổi:** Xuất hiện **sự đánh đổi thực sự (trade-off)** nhờ thành phần $c_{\text{fixed}} \cdot K_{\text{active}}$. Thực nghiệm trực tiếp trên dữ liệu Phường Tây Thạnh ($c_{\text{fixed}} = 50{,}000\text{ VND/xe hoạt động}$):

| Phương án (Phường Tây Thạnh) | $K_{\text{active}}$ (Standby `[0, 0]`) | Quãng đường (`km`) | Nhiên liệu (`L`) | Phát thải $E(R)$ (`kg CO₂`) | Chi phí $C(R)$ (`VND`) | $F_{\text{ward}}$ ($\lambda=0.0$) | $F_{\text{ward}}$ ($\lambda=0.5$) | $F_{\text{ward}}$ ($\lambda=1.0$) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **$R_A$ — Greedy Tây Thạnh (Mốc Ref)** | `3` (`0` tuyến `[0,0]`) | `26.0355` | `3.818736` | `10.234213` | **`235,921.57`** | `1.000000` | **`1.000000`** | **`1.000000`** |
| **$R_B$ — Tách tuyến 1 sang 4 xe** | `4` (`0` tuyến `[0,0]`) | `26.9399` | `3.762338` | **`10.083065`** (`-1.48%`) | `284,652.60` (`+20.66%`) | **`0.985231`** | `1.095894` | `1.206556` |
| **$R_W$ — Nghiệm chứng Step 2** | `3` (`1` tuyến `[0,0]`) | `42.3265` | `6.227921` | `16.690828` (`+63.09%`) | `290,128.22` (`+22.98%`) | `1.630885` | `1.430325` | `1.229766` |

Khi tách tuyến 1 để điều 4 xe hoạt động ($R_B$), tải trọng tích lũy $L_{ij}^k$ trên các chặng giảm xuống giúp lượng nhiên liệu và phát thải CO₂ giảm `-1.48%` (dù tổng cự ly chạy xe tăng nhẹ `+0.9044 km`), nhưng tổng chi phí $C(R)$ lại tăng `+20.66%` do cộng thêm `+50,000 VND` chi phí xuất bến cố định cho xe thứ 4. Trọng số $\lambda \in [0, 1]$ điều chỉnh mức ưu tiên giữa tiết kiệm tổng chi phí (ưu tiên gộp ít xe: tại $\lambda = 0.5$ chọn $R_A$) và ưu tiên giảm phát thải thuần túy (tại $\lambda = 0.0$ chọn $R_B$).

---

## 7. Mã hóa Random-Key và Giải mã Tách tuyến (`src/core/decoder.py`)

1. **Mã hóa Random-Key:** Mỗi cá thể trong SFO là vector thực $X = (x_1, \dots, x_n) \in \mathbb{R}^n$ ứng với danh sách khách hàng có thứ tự `customer_ids = [id_1, ..., id_n]` (không chứa Depot `0`, hỗ trợ cả ID không liên tục). Vector chứa `NaN/Inf` hoặc sai chiều bị từ chối bằng `ValueError`. Hoán vị khách hàng $\pi$ thu được bằng cách sắp xếp tăng dần theo khóa `(x_idx, id_idx)` (tie-break tất định ưu tiên `customer_id` nhỏ hơn khi hai khóa thực bằng nhau).
2. **Greedy Split (`split_mode="greedy"`):** Duyệt tuần tự $\pi$, cộng dồn tải vào xe hiện tại cho đến khi vượt $Q$ thì đóng tuyến về `0` và mở xe mới; nếu tổng số xe vượt $K$ hoặc gặp cạnh có hướng $d(u, v) = \infty$ thì trả trạng thái `INFEASIBLE` kèm mã lỗi (`FLEET_SIZE_EXCEEDED` / `UNREACHABLE_EDGE`).
3. **2D Fleet-Limited Split DP (`split_mode="optimal"`):** Quy hoạch động hai chiều $DP[k][j]$ biểu diễn tổng quãng đường nhỏ nhất để phục vụ $j$ khách hàng đầu tiên của hoán vị $\pi$ bằng đúng $k$ xe hoạt động ($1 \le k \le \min(K, n)$):
   $$DP[k][j] = \min_{\substack{k-1 \le i < j \\ \sum_{m=i+1}^{j} q_{\pi_m} \le Q}} \Big( DP[k-1][i] + \text{cost}\big(0 \to \pi_{i+1} \to \dots \to \pi_j \to 0\big) \Big)$$
   với $DP[0][0] = 0$, $DP[k][j] = +\infty$ ở các trạng thái khác. Nghiệm tốt nhất chọn $k^* = \arg\min_{1 \le k \le K} DP[k][n]$ rồi truy vết ngược mảng `pred[k][j]`; nếu $\min_{1 \le k \le K} DP[k][n] = +\infty$ thì báo `INFEASIBLE` trung thực (không tự động fallback sang Greedy Split).

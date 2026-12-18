"""
Module Giải mã Hoán vị và Cắt tuyến (Decoder Module — Step 3)
Đề tài: Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO-VND
Phụ trách nâng cấp Step 3 (Nhiệm vụ 3): Nguyễn Ngọc Thảo Hiền

Tham chiếu học thuật:
- Bean (1994): Genetic algorithms and random keys for sequencing and optimization.
- Prins (2004), Prins, Lacomme & Prodhon (2014): Order-first split-second methods for vehicle routing problems.
- Vidal (2016): Technical note: Split algorithm in O(n) for the capacitated vehicle routing problem (Mục 4.1: Limited Fleet).

Phạm vi nâng cấp Step 3 (Công việc 3.5 & 3.6):
1. random_key_to_tour:
   - Từ chối vector chứa NaN hoặc Inf (RANDOM_KEY_NON_FINITE).
   - Hỗ trợ truyền danh sách customer_ids tường minh (không giả định cứng luôn là 1..N);
     kiểm tra nghiêm ngặt độ dài khớp vector, cấm chứa Depot 0, cấm ID âm hoặc trùng lặp.
   - Sắp xếp ổn định tất định (tie-break ưu tiên point_id nhỏ hơn khi khóa bằng nhau).
2. split_decoder / greedy_split (Greedy First-Fit Split):
   - Hỗ trợ giới hạn đội xe max_vehicles = K: nếu số tuyến cắt ra > K thì báo INFEASIBLE
     (FLEET_SIZE_EXCEEDED), tuyệt đối không xóa điểm hay tự sửa demand.
3. optimal_split_decoder / optimal_split_dp (Fleet-Limited 2D Dynamic Programming):
   - Nâng cấp từ quy hoạch động 1 chiều V[j] lên 2 chiều DP[k, j] đếm số xe k = 1..K:
     DP[k, j] = min_{0 <= i < j, sum_{t=i+1..j} q_{pi_t} <= Q} { DP[k - 1, i] + g(i + 1, j) }.
   - Hỗ trợ truyền callback route_cost_fn (đánh giá theo khoảng cách hoặc chi phí xanh phụ thuộc tải trọng)
     và làm việc chính xác trên ma trận có hướng bất đối xứng d(u, v) != d(v, u).
"""

from typing import List, Dict, Union, Tuple, Optional, Callable, Any, Sequence
import numpy as np

from ..config import CAPACITY_Q_MAX, DEPOT_INDEX

ZERO_TOLERANCE: float = 1e-9
REENCODE_RANK_OFFSET: int = 1

ERROR_RANDOM_KEY_NON_FINITE: str = "RANDOM_KEY_NON_FINITE"
ERROR_CUSTOMER_IDS_LENGTH_MISMATCH: str = "CUSTOMER_IDS_LENGTH_MISMATCH"
ERROR_DEPOT_IN_CUSTOMER_IDS: str = "DEPOT_IN_CUSTOMER_IDS"
ERROR_DUPLICATE_CUSTOMER_IDS: str = "DUPLICATE_CUSTOMER_IDS"
ERROR_INVALID_CUSTOMER_ID: str = "INVALID_CUSTOMER_ID"
ERROR_NEGATIVE_OR_NAN_DEMAND: str = "NEGATIVE_OR_NAN_DEMAND"
ERROR_DEMAND_EXCEEDS_CAPACITY: str = "DEMAND_EXCEEDS_CAPACITY"
ERROR_FLEET_SIZE_EXCEEDED: str = "FLEET_SIZE_EXCEEDED"
ERROR_UNREACHABLE_EDGE: str = "UNREACHABLE_EDGE"
ERROR_INVALID_DISTANCE_MATRIX: str = "INVALID_DISTANCE_MATRIX"


class RouteDecoder:
    """
    Lớp đóng gói toàn bộ cơ chế biểu diễn và giải mã nghiệm định tuyến:
    1. Chuyển vector số thực liên tục thành Giant Tour (Random-Key Encoding).
    2. Cắt Giant Tour thành tập tuyến xe hợp lệ bằng Greedy Split hoặc Split DP 2 chiều có trần <= K xe.
    3. Mã hóa ngược (Re-encode) từ tập tuyến xe rời rạc về vector số thực liên tục trong (0, 1).
    """

    def __init__(self, capacity_q_max: float = CAPACITY_Q_MAX, depot_index: int = DEPOT_INDEX):
        if float(capacity_q_max) <= 0.0:
            raise ValueError(
                f"Lỗi khởi tạo: Sức chứa xe (capacity_q_max={capacity_q_max}) phải lớn hơn 0."
            )
        self.capacity_q_max: float = float(capacity_q_max)
        self.depot_index: int = int(depot_index)

    def _build_default_customer_ids(self, count: int) -> np.ndarray:
        """Sinh danh sách customer_ids mặc định (1..count khi depot_index=0)."""
        if self.depot_index == 0:
            return np.arange(1, count + 1, dtype=int)
        ids: List[int] = []
        candidate = 0
        while len(ids) < count:
            if candidate != self.depot_index:
                ids.append(candidate)
            candidate += 1
        return np.asarray(ids, dtype=int)

    def _validate_customer_ids(
        self, customer_ids: Sequence[int], expected_len: int
    ) -> np.ndarray:
        """
        Kiểm tra nghiêm ngặt danh sách customer_ids:
        - Khớp kích thước với vector Random-Key.
        - Mọi phần tử là số nguyên hữu hạn không âm, không phải boolean.
        - Không chứa Depot ID và không có ID trùng lặp.
        """
        raw_list = list(customer_ids)
        if len(raw_list) != expected_len:
            raise ValueError(
                f"{ERROR_CUSTOMER_IDS_LENGTH_MISMATCH}: Độ dài customer_ids ({len(raw_list)}) "
                f"không khớp độ dài vector Random-Key ({expected_len})."
            )

        parsed_ids: List[int] = []
        for idx, item in enumerate(raw_list):
            if isinstance(item, (bool, np.bool_)) or item is None:
                raise ValueError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Phần tử customer_ids[{idx}]={item!r} không phải ID nguyên hợp lệ."
                )
            if isinstance(item, (float, np.floating)):
                if (not np.isfinite(item)) or (not float(item).is_integer()):
                    raise ValueError(
                        f"{ERROR_INVALID_CUSTOMER_ID}: Phần tử customer_ids[{idx}]={item!r} phải là số nguyên hữu hạn."
                    )
            cid = int(item)
            if cid < 0:
                raise ValueError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Phần tử customer_ids[{idx}]={cid} không được mang giá trị âm."
                )
            if cid == self.depot_index:
                raise ValueError(
                    f"{ERROR_DEPOT_IN_CUSTOMER_IDS}: Danh sách customer_ids không được chứa Depot ID={self.depot_index}."
                )
            parsed_ids.append(cid)

        seen = set()
        duplicates = []
        for cid in parsed_ids:
            if cid in seen and cid not in duplicates:
                duplicates.append(cid)
            seen.add(cid)
        if duplicates:
            raise ValueError(
                f"{ERROR_DUPLICATE_CUSTOMER_IDS}: Danh sách customer_ids chứa các ID bị trùng lặp: {sorted(duplicates)}."
            )

        return np.asarray(parsed_ids, dtype=int)

    @staticmethod
    def _get_demand_strict(
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        point_id: int,
    ) -> float:
        """Truy xuất nhu cầu rác nghiêm ngặt của một khách hàng (không tự gán 0 nếu thiếu ID)."""
        if isinstance(demands, dict):
            if point_id in demands:
                raw_val = demands[point_id]
            elif str(point_id) in demands:
                raw_val = demands[str(point_id)]
            else:
                raise KeyError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Không tìm thấy nhu cầu rác của điểm ID={point_id} trong từ điển demands."
                )
        else:
            if point_id < 0 or point_id >= len(demands):
                raise IndexError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Điểm thu gom ID={point_id} vượt ngoài phạm vi mảng demands (len={len(demands)})."
                )
            raw_val = demands[point_id]

        if raw_val is None:
            raise ValueError(
                f"{ERROR_NEGATIVE_OR_NAN_DEMAND}: Điểm thu gom ID={point_id} có demand = None."
            )
        val = float(raw_val)
        if np.isnan(val) or np.isinf(val) or val < 0.0:
            raise ValueError(
                f"{ERROR_NEGATIVE_OR_NAN_DEMAND}: Điểm thu gom ID={point_id} có lượng rác bất hợp lệ ({val} kg)."
            )
        return val

    def _validate_giant_tour_and_demands(
        self,
        giant_tour: Union[np.ndarray, Sequence[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        q_limit: float,
    ) -> Tuple[List[int], List[float]]:
        """
        Kiểm tra Giant Tour đầu vào cho bộ chia tuyến:
        - Không chứa Depot giữa Giant Tour, không trùng lặp ID khách hàng.
        - Mọi khách hàng có 0 <= q_i <= Q (nếu q_i > Q ném lỗi rõ ràng, không tự cắt giảm demand).
        """
        tour_list: List[int] = []
        for idx, raw_pt in enumerate(giant_tour):
            if isinstance(raw_pt, (bool, np.bool_)) or raw_pt is None:
                raise ValueError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Phần tử giant_tour[{idx}]={raw_pt!r} không hợp lệ."
                )
            pt = int(raw_pt)
            if pt == self.depot_index:
                raise ValueError(
                    f"{ERROR_DEPOT_IN_CUSTOMER_IDS}: Giant Tour không được chứa Depot ID={self.depot_index} (tại vị trí {idx})."
                )
            if pt < 0:
                raise ValueError(
                    f"{ERROR_INVALID_CUSTOMER_ID}: Giant Tour chứa ID âm ({pt}) tại vị trí {idx}."
                )
            tour_list.append(pt)

        seen = set()
        dup_ids = []
        for pt in tour_list:
            if pt in seen and pt not in dup_ids:
                dup_ids.append(pt)
            seen.add(pt)
        if dup_ids:
            raise ValueError(
                f"{ERROR_DUPLICATE_CUSTOMER_IDS}: Giant Tour chứa khách hàng bị trùng lặp: {sorted(dup_ids)}."
            )

        tour_demands: List[float] = []
        for pt in tour_list:
            d_pt = self._get_demand_strict(demands, pt)
            if d_pt > q_limit + ZERO_TOLERANCE:
                raise ValueError(
                    f"{ERROR_DEMAND_EXCEEDS_CAPACITY}: Điểm thu gom ID={pt} có lượng rác {d_pt:.2f} kg > "
                    f"sức chứa xe Q={q_limit:.2f} kg (tuyệt đối không tự cắt giảm demand)."
                )
            tour_demands.append(d_pt)

        return tour_list, tour_demands

    @staticmethod
    def _validate_distance_matrix(distance_matrix: Union[np.ndarray, Sequence[Sequence[float]]]) -> np.ndarray:
        """Kiểm tra ma trận khoảng cách có hướng vuông 2D, không âm, không NaN, đường chéo = 0 (không ép đối xứng)."""
        mat = np.asarray(distance_matrix, dtype=float)
        if mat.ndim != 2 or mat.shape[0] != mat.shape[1]:
            raise ValueError(
                f"{ERROR_INVALID_DISTANCE_MATRIX}: Ma trận khoảng cách phải vuông 2 chiều (nhận shape={mat.shape})."
            )
        if np.any(np.isnan(mat)):
            bad = np.argwhere(np.isnan(mat))[0]
            raise ValueError(
                f"{ERROR_INVALID_DISTANCE_MATRIX}: Ma trận khoảng cách chứa NaN tại ({int(bad[0])}, {int(bad[1])})."
            )
        if np.any(mat < 0.0):
            bad = np.argwhere(mat < 0.0)[0]
            raise ValueError(
                f"{ERROR_INVALID_DISTANCE_MATRIX}: Ma trận khoảng cách chứa giá trị âm tại ({int(bad[0])}, {int(bad[1])})."
            )
        diag = np.diag(mat)
        if np.any(np.isinf(diag)) or not np.allclose(diag, 0.0, atol=ZERO_TOLERANCE):
            bad_diag = [int(i) for i, val in enumerate(diag) if np.isinf(val) or abs(float(val)) > ZERO_TOLERANCE]
            raise ValueError(
                f"{ERROR_INVALID_DISTANCE_MATRIX}: Đường chéo chính d(i, i) khác 0 tại các nút {bad_diag}."
            )
        return mat

    def random_key_to_tour(
        self,
        vector: Union[np.ndarray, Sequence[float]],
        customer_ids: Optional[Sequence[int]] = None,
    ) -> np.ndarray:
        """
        Chuyển đổi vector số thực liên tục thành chuỗi thứ tự ghé thăm (Giant Tour — Công việc 3.5).

        Quy tắc chuẩn hóa Step 3:
        1. Từ chối ngay lập tức vector không phải 1D, rỗng, hoặc chứa NaN / Inf (T03).
        2. Ánh xạ từng vị trí i của vector sang customer_ids[i] (mặc định 1..N nếu không truyền).
        3. Tie-break tất định và ổn định (T02): sắp tăng dần theo giá trị khóa vector; khi hai phần tử
           có cùng giá trị khóa, luôn ưu tiên khách hàng có point_id nhỏ hơn đứng trước
           (tương đương sắp ổn định kind='stable' trên danh sách ID đã chuẩn hóa tăng dần).
        """
        try:
            vec = np.asarray(vector, dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Lỗi giải mã Random-Key: Không thể chuyển vector sang số thực ({exc}).") from exc

        if vec.ndim != 1:
            raise ValueError(
                f"Lỗi giải mã Random-Key: Vector vị trí phải là mảng 1 chiều (nhận ndim={vec.ndim})."
            )
        if len(vec) == 0:
            raise ValueError("Lỗi giải mã Random-Key: Vector vị trí rỗng, không có điểm thu gom nào.")
        if not np.all(np.isfinite(vec)):
            bad_positions = [int(i) for i in np.where(~np.isfinite(vec))[0]]
            raise ValueError(
                f"{ERROR_RANDOM_KEY_NON_FINITE}: Vector Random-Key chứa giá trị NaN hoặc Inf tại vị trí {bad_positions}."
            )

        if customer_ids is None:
            cids = self._build_default_customer_ids(len(vec))
            # Khi cids đã tăng dần 1..N, argsort(kind='stable') ưu tiên chính xác ID nhỏ hơn khi khóa trùng
            order = np.argsort(vec, kind="stable")
            return cids[order]

        cids = self._validate_customer_ids(customer_ids, expected_len=len(vec))
        # Bước 1: Chuẩn hóa theo point_id tăng dần; Bước 2: argsort(kind='stable') theo khóa thực
        id_order = np.argsort(cids, kind="stable")
        sorted_cids = cids[id_order]
        sorted_vec = vec[id_order]
        key_order = np.argsort(sorted_vec, kind="stable")
        return sorted_cids[key_order]

    def split_decoder(
        self,
        giant_tour: Union[np.ndarray, Sequence[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
        return_detail: bool = False,
    ) -> Union[List[List[int]], Dict[str, Any]]:
        """
        Greedy Split (First-Fit Split — Công việc 3.6.1):
        - Đọc hoán vị từ trái sang phải; chèn khách vào tuyến đang mở nếu tổng tải <= Q;
          nếu vượt Q thì khép tuyến về Depot và mở tuyến mới.
        - Nếu truyền max_vehicles = K và số tuyến cần dùng > K: báo INFEASIBLE (FLEET_SIZE_EXCEEDED),
          tuyệt đối không tự sửa demand hay bỏ bớt khách.
        """
        q_limit = float(capacity_q_max) if capacity_q_max is not None else self.capacity_q_max
        if q_limit <= 0.0:
            raise ValueError(f"Sức chứa xe capacity_q_max phải > 0 (nhận {q_limit}).")
        if max_vehicles is not None and int(max_vehicles) <= 0:
            raise ValueError(f"Giới hạn số xe max_vehicles (K) phải > 0 (nhận {max_vehicles}).")

        tour_list, tour_demands = self._validate_giant_tour_and_demands(giant_tour, demands, q_limit)
        if not tour_list:
            if return_detail:
                return {
                    "algorithm": "Greedy Split",
                    "status": "FEASIBLE",
                    "is_valid": True,
                    "error_codes": [],
                    "reason": None,
                    "routes": [],
                    "route_loads": [],
                    "active_vehicle_count": 0,
                    "max_vehicles": int(max_vehicles) if max_vehicles is not None else None,
                }
            return []

        routes: List[List[int]] = []
        route_loads: List[float] = []
        current_route: List[int] = [self.depot_index]
        current_load: float = 0.0

        for point, point_demand in zip(tour_list, tour_demands):
            if current_load + point_demand <= q_limit + ZERO_TOLERANCE:
                current_route.append(point)
                current_load += point_demand
            else:
                current_route.append(self.depot_index)
                routes.append(current_route)
                route_loads.append(round(current_load, 6))

                current_route = [self.depot_index, point]
                current_load = point_demand

        if len(current_route) > 1:
            current_route.append(self.depot_index)
            routes.append(current_route)
            route_loads.append(round(current_load, 6))

        k_limit = int(max_vehicles) if max_vehicles is not None else None
        if k_limit is not None and len(routes) > k_limit:
            reason = (
                f"INFEASIBLE [{ERROR_FLEET_SIZE_EXCEEDED}]: Greedy Split cần {len(routes)} tuyến xe "
                f"cho Giant Tour hiện tại, vượt giới hạn đội xe K={k_limit} (tuyệt đối không tự sửa demand)."
            )
            if return_detail:
                return {
                    "algorithm": "Greedy Split",
                    "status": "INFEASIBLE",
                    "is_valid": False,
                    "error_codes": [ERROR_FLEET_SIZE_EXCEEDED],
                    "reason": reason,
                    "routes": [],
                    "unconstrained_greedy_routes": routes,
                    "route_loads": route_loads,
                    "required_vehicles": len(routes),
                    "active_vehicle_count": 0,
                    "max_vehicles": k_limit,
                }
            raise ValueError(reason)

        if return_detail:
            return {
                "algorithm": "Greedy Split",
                "status": "FEASIBLE",
                "is_valid": True,
                "error_codes": [],
                "reason": None,
                "routes": routes,
                "route_loads": route_loads,
                "active_vehicle_count": len(routes),
                "max_vehicles": k_limit,
            }
        return routes

    def greedy_split(
        self,
        giant_tour: Union[np.ndarray, Sequence[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Hàm tiện ích trả trực tiếp từ điển kết quả chi tiết (FEASIBLE / INFEASIBLE) của Greedy Split."""
        res = self.split_decoder(
            giant_tour=giant_tour,
            demands=demands,
            capacity_q_max=capacity_q_max,
            max_vehicles=max_vehicles,
            return_detail=True,
        )
        assert isinstance(res, dict)
        return res

    def _precompute_feasible_segments(
        self,
        tour_list: List[int],
        tour_demands: List[float],
        q_limit: float,
        mat: Optional[np.ndarray],
        route_cost_fn: Optional[Callable[[List[int]], float]],
    ) -> List[List[Tuple[int, float, float]]]:
        """
        Tiền xử lý toàn bộ cung khả thi (i -> j_end) trên đồ thị phụ trợ DAG của Giant Tour:
        Mỗi phần tử tại danh sách feasible_arcs[i] là bộ (j_end, seg_cost, seg_load) ứng với
        chuyến xe hợp lệ [depot, pi_{i+1}, ..., pi_{j_end}, depot] có tổng tải <= Q và chi phí hữu hạn.
        """
        n = len(tour_list)
        n_nodes = mat.shape[0] if mat is not None else 0
        if mat is not None and not (0 <= self.depot_index < n_nodes):
            raise ValueError(
                f"{ERROR_INVALID_DISTANCE_MATRIX}: Depot ID={self.depot_index} nằm ngoài ma trận {n_nodes}x{n_nodes}."
            )

        feasible_arcs: List[List[Tuple[int, float, float]]] = [[] for _ in range(n)]

        for i in range(n):
            load = 0.0
            internal_dist = 0.0
            path_broken = False

            for j in range(i, n):
                cust = tour_list[j]
                load += tour_demands[j]
                if load > q_limit + ZERO_TOLERANCE:
                    break

                if route_cost_fn is not None:
                    cand_route = [self.depot_index] + tour_list[i : j + 1] + [self.depot_index]
                    seg_cost = float(route_cost_fn(cand_route))
                    if np.isnan(seg_cost) or seg_cost < 0.0:
                        raise ValueError(
                            f"Hàm route_cost_fn trả về chi phí không hợp lệ ({seg_cost}) cho tuyến {cand_route}."
                        )
                    if np.isinf(seg_cost):
                        continue
                else:
                    assert mat is not None
                    if not (0 <= cust < n_nodes):
                        raise ValueError(
                            f"{ERROR_INVALID_CUSTOMER_ID}: Khách hàng ID={cust} vượt kích thước ma trận {n_nodes}x{n_nodes}."
                        )
                    if j == i:
                        d_out = float(mat[self.depot_index, cust])
                        if not np.isfinite(d_out):
                            path_broken = True
                            break
                        internal_dist = d_out
                    else:
                        prev_cust = tour_list[j - 1]
                        d_step = float(mat[prev_cust, cust])
                        if not np.isfinite(d_step):
                            path_broken = True
                            break
                        internal_dist += d_step

                    d_back = float(mat[cust, self.depot_index])
                    if not np.isfinite(d_back):
                        # Cạnh từ cust về depot bị đứt, nhưng vẫn có thể đi tiếp từ cust sang khách kế tiếp rồi mới về depot
                        continue
                    seg_cost = internal_dist + d_back

                feasible_arcs[i].append((j + 1, seg_cost, load))

            if path_broken:
                continue

        return feasible_arcs

    def optimal_split_decoder(
        self,
        giant_tour: Union[np.ndarray, Sequence[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        distance_matrix: Optional[Union[np.ndarray, Sequence[Sequence[float]]]] = None,
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
        route_cost_fn: Optional[Callable[[List[int]], float]] = None,
        return_detail: bool = False,
    ) -> Union[List[List[int]], Dict[str, Any]]:
        """
        Split tối ưu bằng Quy hoạch động trên Giant Tour (Công việc 3.6.2 & 3.6.3):
        - Khi truyền max_vehicles = K: giải bài toán Quy hoạch động 2 chiều có đếm số tuyến k <= K:
            DP[k, j] = min_{0 <= i < j, sum_{t=i+1..j} q_{pi_t} <= Q} { DP[k - 1, i] + g(i + 1, j) }
          Sau đó chọn k* = argmin_{1 <= k <= K} DP[k, n]. Nếu mọi DP[k, n] = +inf -> trả INFEASIBLE.
        - Khi max_vehicles = None: giải Quy hoạch động không giới hạn số xe (tương đương K = n).
        - Hỗ trợ cả ma trận khoảng cách có hướng distance_matrix lẫn hàm chi phí tùy chỉnh route_cost_fn.
        """
        if distance_matrix is None and route_cost_fn is None:
            raise ValueError(
                "optimal_split_decoder yêu cầu cung cấp ít nhất distance_matrix hoặc route_cost_fn."
            )

        q_limit = float(capacity_q_max) if capacity_q_max is not None else self.capacity_q_max
        if q_limit <= 0.0:
            raise ValueError(f"Sức chứa xe capacity_q_max phải > 0 (nhận {q_limit}).")
        if max_vehicles is not None and int(max_vehicles) <= 0:
            raise ValueError(f"Giới hạn số xe max_vehicles (K) phải > 0 (nhận {max_vehicles}).")

        mat = self._validate_distance_matrix(distance_matrix) if distance_matrix is not None else None
        tour_list, tour_demands = self._validate_giant_tour_and_demands(giant_tour, demands, q_limit)
        n = len(tour_list)

        if n == 0:
            if return_detail:
                return {
                    "algorithm": "Optimal Split DP (2D Fleet-Limited)",
                    "status": "FEASIBLE",
                    "is_valid": True,
                    "error_codes": [],
                    "reason": None,
                    "routes": [],
                    "route_loads": [],
                    "total_cost": 0.0,
                    "active_vehicle_count": 0,
                    "max_vehicles": int(max_vehicles) if max_vehicles is not None else None,
                }
            return []

        feasible_arcs = self._precompute_feasible_segments(
            tour_list=tour_list,
            tour_demands=tour_demands,
            q_limit=q_limit,
            mat=mat,
            route_cost_fn=route_cost_fn,
        )

        k_limit = int(max_vehicles) if max_vehicles is not None else n
        k_rows = min(k_limit, n)

        # Bảng quy hoạch động 2 chiều DP[k, j] (k = 0..k_rows, j = 0..n)
        dp = np.full((k_rows + 1, n + 1), np.inf, dtype=float)
        pred = np.full((k_rows + 1, n + 1), -1, dtype=int)
        seg_load_at = np.zeros((k_rows + 1, n + 1), dtype=float)
        dp[0, 0] = 0.0

        for k in range(1, k_rows + 1):
            for i in range(k - 1, n):
                prev_cost = dp[k - 1, i]
                if np.isinf(prev_cost):
                    continue
                for j_end, arc_cost, arc_load in feasible_arcs[i]:
                    cand_cost = prev_cost + arc_cost
                    if cand_cost + ZERO_TOLERANCE < dp[k, j_end]:
                        dp[k, j_end] = cand_cost
                        pred[k, j_end] = i
                        seg_load_at[k, j_end] = arc_load

        # Tìm số xe k* in [1..k_rows] cho tổng chi phí nhỏ nhất tại cột j = n
        best_k = -1
        best_cost = float("inf")
        for k in range(1, k_rows + 1):
            if dp[k, n] + ZERO_TOLERANCE < best_cost:
                best_cost = float(dp[k, n])
                best_k = k

        if best_k == -1 or np.isinf(best_cost):
            # Phân biệt rõ đồ thị đứt cạnh (UNREACHABLE_EDGE) với thiếu số xe (FLEET_SIZE_EXCEEDED)
            reachable_unconstrained = False
            visited_nodes = {0}
            stack = [0]
            while stack:
                node_idx = stack.pop()
                if node_idx == n:
                    reachable_unconstrained = True
                    break
                if node_idx < n:
                    for nxt_idx, _, _ in feasible_arcs[node_idx]:
                        if nxt_idx not in visited_nodes:
                            visited_nodes.add(nxt_idx)
                            stack.append(nxt_idx)

            if not reachable_unconstrained:
                error_code = ERROR_UNREACHABLE_EDGE
                reason = (
                    f"INFEASIBLE [{error_code}]: Không tồn tại cách chia Giant Tour ({n} khách) "
                    f"thỏa sức chứa Q={q_limit:.2f} kg trên mạng đường có hướng."
                )
            else:
                error_code = ERROR_FLEET_SIZE_EXCEEDED
                reason = (
                    f"INFEASIBLE [{error_code}]: Không tồn tại cách chia Giant Tour ({n} khách) "
                    f"thỏa sức chứa Q={q_limit:.2f} kg với không quá K={int(max_vehicles)} xe."
                )
            if return_detail:
                return {
                    "algorithm": "Optimal Split DP (2D Fleet-Limited)",
                    "status": "INFEASIBLE",
                    "is_valid": False,
                    "error_codes": [error_code],
                    "reason": reason,
                    "routes": [],
                    "route_loads": [],
                    "total_cost": float("inf"),
                    "active_vehicle_count": 0,
                    "max_vehicles": int(max_vehicles) if max_vehicles is not None else None,
                    "dp_end_costs_by_k": {int(k): float(dp[k, n]) for k in range(1, k_rows + 1)},
                }
            raise ValueError(reason)

        # Truy vết ngược từ (best_k, n) về (0, 0) để khôi phục đúng best_k tuyến xe
        routes: List[List[int]] = []
        route_loads: List[float] = []
        curr = n
        for k in range(best_k, 0, -1):
            prev_idx = int(pred[k, curr])
            segment = tour_list[prev_idx:curr]
            routes.append([self.depot_index] + segment + [self.depot_index])
            route_loads.append(round(float(seg_load_at[k, curr]), 6))
            curr = prev_idx

        routes.reverse()
        route_loads.reverse()

        if return_detail:
            return {
                "algorithm": "Optimal Split DP (2D Fleet-Limited)",
                "status": "FEASIBLE",
                "is_valid": True,
                "error_codes": [],
                "reason": None,
                "routes": routes,
                "route_loads": route_loads,
                "total_cost": best_cost,
                "active_vehicle_count": len(routes),
                "max_vehicles": int(max_vehicles) if max_vehicles is not None else None,
                "dp_end_costs_by_k": {int(k): float(dp[k, n]) for k in range(1, k_rows + 1)},
            }
        return routes

    def optimal_split_dp(
        self,
        giant_tour: Union[np.ndarray, Sequence[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        distance_matrix: Optional[Union[np.ndarray, Sequence[Sequence[float]]]] = None,
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
        route_cost_fn: Optional[Callable[[List[int]], float]] = None,
    ) -> Dict[str, Any]:
        """Hàm tiện ích trả trực tiếp từ điển kết quả chi tiết của Quy hoạch động 2 chiều DP[k, j]."""
        res = self.optimal_split_decoder(
            giant_tour=giant_tour,
            demands=demands,
            distance_matrix=distance_matrix,
            capacity_q_max=capacity_q_max,
            max_vehicles=max_vehicles,
            route_cost_fn=route_cost_fn,
            return_detail=True,
        )
        assert isinstance(res, dict)
        return res

    def decode(
        self,
        vector: Union[np.ndarray, Sequence[float]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        capacity_q_max: Optional[float] = None,
        distance_matrix: Optional[np.ndarray] = None,
        split_mode: str = "greedy",
        customer_ids: Optional[Sequence[int]] = None,
        max_vehicles: Optional[int] = None,
        route_cost_fn: Optional[Callable[[List[int]], float]] = None,
        return_detail: bool = False,
    ) -> Union[List[List[int]], Dict[str, Any]]:
        """
        Giải mã hoàn chỉnh từ vector số thực sang tập các tuyến xe hợp lệ.
        Hỗ trợ cả 'greedy' (Greedy Split) và 'optimal' (2D Fleet-Limited Split DP).
        """
        giant_tour = self.random_key_to_tour(vector, customer_ids=customer_ids)
        mode_norm = split_mode.strip().lower()
        if mode_norm in ("optimal", "dp", "split_dp"):
            return self.optimal_split_decoder(
                giant_tour=giant_tour,
                demands=demands,
                distance_matrix=distance_matrix,
                capacity_q_max=capacity_q_max,
                max_vehicles=max_vehicles,
                route_cost_fn=route_cost_fn,
                return_detail=return_detail,
            )
        return self.split_decoder(
            giant_tour=giant_tour,
            demands=demands,
            capacity_q_max=capacity_q_max,
            max_vehicles=max_vehicles,
            return_detail=return_detail,
        )

    def tour_to_random_key(
        self,
        routes: List[List[int]],
        dimension: int,
        customer_ids: Optional[Sequence[int]] = None,
    ) -> np.ndarray:
        """
        Mã hóa ngược (Re-encoding): Chuyển tập tuyến xe rời rạc về vector số thực liên tục trong (0, 1)
        để đồng bộ nghiệm cải thiện từ VND về lại cá thể ưu tú trong quần thể SFO.
        """
        if int(dimension) <= 0:
            raise ValueError(f"Số chiều dimension phải > 0 (nhận {dimension}).")

        dim = int(dimension)
        cids = (
            self._validate_customer_ids(customer_ids, expected_len=dim)
            if customer_ids is not None
            else self._build_default_customer_ids(dim)
        )
        id_to_pos = {int(cid): pos for pos, cid in enumerate(cids.tolist())}

        ordered_points: List[int] = []
        seen = set()
        for route in routes:
            for raw_pt in route:
                pt = int(raw_pt)
                if pt != self.depot_index and pt in id_to_pos and pt not in seen:
                    ordered_points.append(pt)
                    seen.add(pt)

        for cid in cids.tolist():
            if int(cid) not in seen:
                ordered_points.append(int(cid))
                seen.add(int(cid))

        vector = np.zeros(dim, dtype=float)
        denominator = float(len(ordered_points) + REENCODE_RANK_OFFSET)
        for rank, pt_id in enumerate(ordered_points):
            pos = id_to_pos[pt_id]
            vector[pos] = float(rank + REENCODE_RANK_OFFSET) / denominator

        return vector

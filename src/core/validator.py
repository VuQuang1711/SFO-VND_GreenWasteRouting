"""
Module Kiểm tra Tính Hợp lệ của Nghiệm (Solution Validator Module — Step 3)
Đề tài: Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO-VND
Phụ trách nâng cấp Step 3 (Nhiệm vụ 3): Nguyễn Ngọc Thảo Hiền

Phạm vi thẩm định (6 nhóm ràng buộc cứng — Công việc 3.2 & 3.7):
1. Bao phủ khách hàng 100% và đúng 1 lần: CUSTOMER_MISSING, CUSTOMER_DUPLICATE, UNKNOWN_CUSTOMER_ID (chỉ rõ danh sách ID).
2. Quy tắc đóng/mở tại Depot và cấm Depot nằm giữa tuyến: INVALID_DEPOT_TERMINAL, INTERIOR_DEPOT_VISIT.
3. Miền giá trị nhu cầu rác và tải trọng tuyến: INVALID_DEPOT_DEMAND, NEGATIVE_OR_NAN_DEMAND,
   DEMAND_EXCEEDS_CAPACITY (q_i > Q), OVER_CAPACITY (tổng tuyến > Q) — tuyệt đối không tự sửa demand.
4. Phân tách xe hoạt động (active_vehicles) và xe dự phòng rỗng [0, 0] (standby_vehicles);
   kiểm tra số xe hoạt động <= K (FLEET_SIZE_EXCEEDED).
5. Kiểm định ma trận khoảng cách có hướng (không ép đối xứng d(i,j) == d(j,i)):
   INVALID_DISTANCE_MATRIX, NAN_DISTANCE, NEGATIVE_DISTANCE, INVALID_DIAGONAL.
6. Kiểm tra từng cạnh di chuyển thực tế theo đúng chiều có hướng d(u, v) < inf (UNREACHABLE_EDGE).
"""

from typing import List, Dict, Tuple, Union, Set, Optional, Any
import numpy as np

from ..config import CAPACITY_Q_MAX, DEPOT_INDEX

# Hằng số kiểm định số học (không dùng magic numbers trực tiếp trong nhánh xử lý)
ZERO_TOLERANCE: float = 1e-9
MIN_CLOSED_ROUTE_LENGTH: int = 2
STANDBY_ROUTE_LENGTH: int = 2

# Bộ mã lỗi chuẩn hóa Step 3 (giao kèo chung giữa Validator - Evaluator - Greedy - Unit Tests)
ERROR_CUSTOMER_MISSING: str = "CUSTOMER_MISSING"
ERROR_CUSTOMER_DUPLICATE: str = "CUSTOMER_DUPLICATE"
ERROR_UNKNOWN_CUSTOMER_ID: str = "UNKNOWN_CUSTOMER_ID"
ERROR_INVALID_DEPOT_TERMINAL: str = "INVALID_DEPOT_TERMINAL"
ERROR_INTERIOR_DEPOT_VISIT: str = "INTERIOR_DEPOT_VISIT"
ERROR_INVALID_DEPOT_DEMAND: str = "INVALID_DEPOT_DEMAND"
ERROR_NEGATIVE_OR_NAN_DEMAND: str = "NEGATIVE_OR_NAN_DEMAND"
ERROR_DEMAND_EXCEEDS_CAPACITY: str = "DEMAND_EXCEEDS_CAPACITY"
ERROR_OVER_CAPACITY: str = "OVER_CAPACITY"
ERROR_FLEET_SIZE_EXCEEDED: str = "FLEET_SIZE_EXCEEDED"
ERROR_INVALID_DISTANCE_MATRIX: str = "INVALID_DISTANCE_MATRIX"
ERROR_NAN_DISTANCE: str = "NAN_DISTANCE"
ERROR_NEGATIVE_DISTANCE: str = "NEGATIVE_DISTANCE"
ERROR_INVALID_DIAGONAL: str = "INVALID_DIAGONAL"
ERROR_UNREACHABLE_EDGE: str = "UNREACHABLE_EDGE"


class RouteValidator:
    """
    Lớp thẩm định tính hợp lệ của phương án định tuyến trước khi đưa vào RouteEvaluator.
    Hỗ trợ cả giao diện chi tiết dạng dict (validate_detailed / return_dict=True)
    lẫn giao diện tuple 3 phần tử truyền thống để tương thích ngược 100%.
    """

    def __init__(self, capacity_q_max: float = CAPACITY_Q_MAX, depot_index: int = DEPOT_INDEX):
        """
        Khởi tạo bộ kiểm tra ràng buộc.

        Tham số:
        - capacity_q_max: Ngưỡng tải trọng tối đa của mỗi xe thu gom (kg).
        - depot_index: Chỉ số trạm tập kết Depot (mặc định từ config là 0).
        """
        if float(capacity_q_max) <= 0.0:
            raise ValueError(f"Sức chứa tối đa capacity_q_max phải > 0 (nhận {capacity_q_max}).")
        self.capacity_q_max: float = float(capacity_q_max)
        self.depot_index: int = int(depot_index)
        self.last_validation_result: Optional[Dict[str, Any]] = None

    def _resolve_required_customers(
        self,
        total_customers: Optional[int] = None,
        customer_ids: Optional[List[int]] = None,
    ) -> Set[int]:
        """Xác định tập ID khách hàng bắt buộc phải phục vụ (không chứa Depot)."""
        if customer_ids is not None:
            resolved_list = [int(cid) for cid in customer_ids]
            if self.depot_index in resolved_list:
                raise ValueError(
                    f"Danh sách customer_ids không được chứa Depot ID={self.depot_index}."
                )
            if len(set(resolved_list)) != len(resolved_list):
                raise ValueError("Danh sách customer_ids đầu vào chứa ID bị trùng lặp.")
            return set(resolved_list)

        if total_customers is None or int(total_customers) < 0:
            raise ValueError("Phải cung cấp total_customers >= 0 hoặc danh sách customer_ids hợp lệ.")

        count = int(total_customers)
        if self.depot_index == 0:
            return set(range(1, count + 1))

        required: Set[int] = set()
        candidate_id = 0
        while len(required) < count:
            if candidate_id != self.depot_index:
                required.add(candidate_id)
            candidate_id += 1
        return required

    @staticmethod
    def _try_get_demand(
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        point_id: int,
    ) -> Tuple[bool, float]:
        """Truy xuất nhu cầu rác an toàn, trả về (found, value) mà không tự gán 0 cho điểm thiếu."""
        if isinstance(demands, dict):
            if point_id in demands:
                val = demands[point_id]
            elif str(point_id) in demands:
                val = demands[str(point_id)]
            else:
                return False, float("nan")
            return (True, float("nan")) if val is None else (True, float(val))

        if 0 <= point_id < len(demands):
            val = demands[point_id]
            return (True, float("nan")) if val is None else (True, float(val))
        return False, float("nan")

    def split_active_and_standby_routes(
        self, routes: List[List[int]]
    ) -> Tuple[List[List[int]], List[List[int]]]:
        """
        Tách danh sách tuyến thành:
        - active_vehicles: Các tuyến có phục vụ khách hàng (hoặc tuyến cấu trúc lỗi không phải [depot, depot]).
        - standby_vehicles: Các tuyến xe dự phòng đứng tại kho đúng chuẩn [depot, depot].
        """
        active_vehicles: List[List[int]] = []
        standby_vehicles: List[List[int]] = []

        for route in routes:
            norm_route = [int(node) for node in route]
            is_standby = (
                len(norm_route) == STANDBY_ROUTE_LENGTH
                and norm_route[0] == self.depot_index
                and norm_route[1] == self.depot_index
            )
            if is_standby:
                standby_vehicles.append(norm_route)
            else:
                active_vehicles.append(norm_route)

        return active_vehicles, standby_vehicles

    def check_full_and_unique_coverage(
        self,
        routes: List[List[int]],
        total_customers: int,
        customer_ids: Optional[List[int]] = None,
    ) -> Tuple[bool, str]:
        """
        Ràng buộc 1: Phục vụ đầy đủ 100% và duy nhất mỗi khách hàng đúng 1 lần.
        Giữ chữ ký trả về (is_valid, message) tương thích ngược và liệt kê rõ từng ID lỗi.
        """
        required_points = self._resolve_required_customers(total_customers, customer_ids)
        visited_points: List[int] = [
            int(pt)
            for route in routes
            for pt in route
            if int(pt) != self.depot_index
        ]

        seen: Set[int] = set()
        duplicates: Set[int] = set()
        for pt in visited_points:
            if pt in seen:
                duplicates.add(pt)
            seen.add(pt)

        missing_points = required_points - seen
        extra_points = seen - required_points

        issues: List[str] = []
        if duplicates:
            dup_sorted = sorted(duplicates)
            issues.append(
                f"[{ERROR_CUSTOMER_DUPLICATE}] Vi phạm tính duy nhất: Các điểm thu gom {dup_sorted} bị ghé thăm nhiều hơn 1 lần."
            )
        if missing_points:
            miss_sorted = sorted(missing_points)
            issues.append(
                f"[{ERROR_CUSTOMER_MISSING}] Vi phạm độ bao phủ: Bỏ sót {len(miss_sorted)} điểm thu gom chưa phục vụ: {miss_sorted}."
            )
        if extra_points:
            unk_sorted = sorted(extra_points)
            issues.append(
                f"[{ERROR_UNKNOWN_CUSTOMER_ID}] Vi phạm dữ liệu: Xuất hiện các điểm lạ ngoài danh sách thu gom: {unk_sorted}."
            )

        if issues:
            return False, " | ".join(issues)

        return True, "Thỏa mãn: Toàn bộ 100% các điểm thu gom được phục vụ đầy đủ và duy nhất đúng 1 lần."

    def check_depot_start_and_end(self, routes: List[List[int]]) -> Tuple[bool, str]:
        """
        Ràng buộc 2: Mọi tuyến xe phải đóng/mở tại Depot và không có Depot nằm giữa tuyến.
        """
        for r_idx, route in enumerate(routes):
            if len(route) < MIN_CLOSED_ROUTE_LENGTH:
                return (
                    False,
                    f"[{ERROR_INVALID_DEPOT_TERMINAL}] Vi phạm Depot ở Tuyến xe #{r_idx + 1}: "
                    f"Độ dài tuyến ({len(route)}) không đủ chu trình đóng mở tại Depot {self.depot_index}.",
                )
            if int(route[0]) != self.depot_index:
                return (
                    False,
                    f"[{ERROR_INVALID_DEPOT_TERMINAL}] Vi phạm Depot ở Tuyến xe #{r_idx + 1}: "
                    f"Tuyến xe không bắt đầu tại Depot {self.depot_index} (bắt đầu tại {route[0]}).",
                )
            if int(route[-1]) != self.depot_index:
                return (
                    False,
                    f"[{ERROR_INVALID_DEPOT_TERMINAL}] Vi phạm Depot ở Tuyến xe #{r_idx + 1}: "
                    f"Tuyến xe không kết thúc quay về Depot {self.depot_index} (kết thúc tại {route[-1]}).",
                )
            interior_positions = [
                pos for pos, node in enumerate(route[1:-1], start=1) if int(node) == self.depot_index
            ]
            if interior_positions:
                return (
                    False,
                    f"[{ERROR_INTERIOR_DEPOT_VISIT}] Vi phạm Depot ở Tuyến xe #{r_idx + 1}: "
                    f"Xuất hiện Depot {self.depot_index} nằm giữa tuyến tại vị trí {interior_positions} (tuyến={route}).",
                )

        return True, "Thỏa mãn: Tất cả các tuyến xe đều xuất phát/kết thúc tại Depot và không có Depot giữa tuyến."

    def check_capacity(
        self,
        routes: List[List[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        capacity_q_max: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """
        Ràng buộc 3: Kiểm tra miền giá trị demand (không âm, không NaN/Inf, đơn điểm <= Q)
        và tổng lượng rác từng tuyến không vượt sức chứa Q.
        """
        q_limit = float(capacity_q_max) if capacity_q_max is not None else self.capacity_q_max

        for r_idx, route in enumerate(routes):
            total_load = 0.0
            for raw_pt in route:
                pt = int(raw_pt)
                if pt == self.depot_index:
                    continue
                found, d_val = self._try_get_demand(demands, pt)
                if (not found) or np.isnan(d_val) or np.isinf(d_val) or d_val < 0.0:
                    return (
                        False,
                        f"[{ERROR_NEGATIVE_OR_NAN_DEMAND}] Demand không hợp lệ tại điểm ID={pt} (giá trị={d_val}).",
                    )
                if d_val > q_limit + ZERO_TOLERANCE:
                    return (
                        False,
                        f"[{ERROR_DEMAND_EXCEEDS_CAPACITY}] Điểm thu gom ID={pt} có demand={d_val:.2f} kg "
                        f"vượt quá sức chứa tối đa Q={q_limit:.2f} kg (không tự cắt giảm demand).",
                    )
                total_load += d_val

            if total_load > q_limit + ZERO_TOLERANCE:
                return (
                    False,
                    f"[{ERROR_OVER_CAPACITY}] Vi phạm tải trọng ở Tuyến xe #{r_idx + 1}: "
                    f"Tổng khối lượng rác gom là {total_load:.2f} kg, vượt sức chứa Q={q_limit:.2f} kg "
                    f"(vượt {(total_load - q_limit):.2f} kg).",
                )

        return True, "Thỏa mãn: Nhu cầu rác hợp lệ và không có xe nào vượt quá tải trọng thiết kế."

    def check_directed_distance_matrix(
        self,
        routes: List[List[int]],
        distance_matrix: Union[np.ndarray, List[List[float]]],
    ) -> Tuple[bool, List[str], List[str], Dict[str, Any]]:
        """
        Ràng buộc 5 & 6: Kiểm tra ma trận khoảng cách có hướng và tính hữu hạn của từng cạnh đi thực tế d(u, v).
        Lưu ý quan trọng: TUYỆT ĐỐI KHÔNG ép ma trận phải đối xứng d(i, j) == d(j, i) để bảo toàn mạng đường một chiều.
        """
        codes: List[str] = []
        messages: List[str] = []
        details: Dict[str, Any] = {
            "nan_entries": [],
            "negative_entries": [],
            "invalid_diagonal_indices": [],
            "unreachable_edges": [],
        }

        mat = np.asarray(distance_matrix, dtype=float)
        if mat.ndim != 2 or mat.shape[0] != mat.shape[1]:
            codes.append(ERROR_INVALID_DISTANCE_MATRIX)
            messages.append(
                f"[{ERROR_INVALID_DISTANCE_MATRIX}] Ma trận khoảng cách phải là ma trận vuông 2D (nhận shape={mat.shape})."
            )
            return False, codes, messages, details

        n_nodes = mat.shape[0]

        if np.any(np.isnan(mat)):
            nan_coords = [(int(u), int(v)) for u, v in np.argwhere(np.isnan(mat))]
            details["nan_entries"] = nan_coords
            codes.append(ERROR_NAN_DISTANCE)
            messages.append(
                f"[{ERROR_NAN_DISTANCE}] Ma trận khoảng cách chứa giá trị NaN tại {nan_coords[:10]} "
                f"(cấm tự gán 0 hoặc fallback Haversine)."
            )

        finite_mask = ~np.isnan(mat)
        if np.any(mat[finite_mask] < 0.0):
            neg_coords = [(int(u), int(v)) for u, v in np.argwhere(finite_mask & (mat < 0.0))]
            details["negative_entries"] = neg_coords
            codes.append(ERROR_NEGATIVE_DISTANCE)
            messages.append(
                f"[{ERROR_NEGATIVE_DISTANCE}] Ma trận khoảng cách chứa giá trị âm tại {neg_coords[:10]}."
            )

        diag = np.diag(mat)
        bad_diag = [
            int(idx)
            for idx, val in enumerate(diag)
            if np.isnan(val) or np.isinf(val) or abs(float(val)) > ZERO_TOLERANCE
        ]
        if bad_diag:
            details["invalid_diagonal_indices"] = bad_diag
            codes.append(ERROR_INVALID_DIAGONAL)
            messages.append(
                f"[{ERROR_INVALID_DIAGONAL}] Đường chéo chính d(i, i) khác 0 tại các nút {bad_diag}."
            )

        unreachable_edges: List[Dict[str, int]] = []
        for r_idx, route in enumerate(routes):
            if len(route) < MIN_CLOSED_ROUTE_LENGTH:
                continue
            for step_idx in range(len(route) - 1):
                u = int(route[step_idx])
                v = int(route[step_idx + 1])
                if not (0 <= u < n_nodes and 0 <= v < n_nodes):
                    if ERROR_INVALID_DISTANCE_MATRIX not in codes:
                        codes.append(ERROR_INVALID_DISTANCE_MATRIX)
                    messages.append(
                        f"[{ERROR_INVALID_DISTANCE_MATRIX}] Tuyến #{r_idx + 1} chứa cạnh ({u}->{v}) "
                        f"vượt ngoài kích thước ma trận {n_nodes}x{n_nodes}."
                    )
                    continue

                d_uv = mat[u, v]
                if np.isinf(d_uv) or np.isnan(d_uv):
                    unreachable_edges.append({"route_index": r_idx + 1, "from": u, "to": v})

        if unreachable_edges:
            details["unreachable_edges"] = unreachable_edges
            edge_labels = [f"Tuyến #{e['route_index']}: ({e['from']}->{e['to']})" for e in unreachable_edges]
            codes.append(ERROR_UNREACHABLE_EDGE)
            messages.append(
                f"[{ERROR_UNREACHABLE_EDGE}] Phát hiện cạnh có hướng không thể đi qua (d(u, v) = inf/NaN): "
                f"{', '.join(edge_labels)}. Tuyệt đối không thay bằng Haversine hoặc 0."
            )

        return (len(codes) == 0), codes, messages, details

    def validate_detailed(
        self,
        routes: List[List[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        total_customers: Optional[int] = None,
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
        distance_matrix: Optional[Union[np.ndarray, List[List[float]]]] = None,
        customer_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Kiểm định toàn diện 6 nhóm ràng buộc cứng và trả về cấu trúc chi tiết chuẩn Step 3
        (phục vụ trực tiếp RouteEvaluator, GreedyNearestNeighbor và đối chiếu báo cáo Mục 8.2).
        """
        q_limit = float(capacity_q_max) if capacity_q_max is not None else self.capacity_q_max
        required_points = self._resolve_required_customers(total_customers, customer_ids)

        error_codes: List[str] = []
        messages: List[str] = []

        def _add_error(code: str, msg: str) -> None:
            if code not in error_codes:
                error_codes.append(code)
            messages.append(msg)

        # Phân tách tuyến hoạt động và tuyến xe dự phòng [0, 0]
        active_vehicles: List[List[int]] = []
        standby_vehicles: List[List[int]] = []
        invalid_terminal_routes: List[int] = []
        interior_depot_routes: List[Dict[str, Any]] = []

        # 1. Kiểm tra quy tắc Depot và phân loại xe active / standby
        for r_idx, raw_route in enumerate(routes):
            route = [int(node) for node in raw_route]
            if len(route) < MIN_CLOSED_ROUTE_LENGTH:
                invalid_terminal_routes.append(r_idx + 1)
                _add_error(
                    ERROR_INVALID_DEPOT_TERMINAL,
                    f"[{ERROR_INVALID_DEPOT_TERMINAL}] Tuyến xe #{r_idx + 1} có độ dài {len(route)} < 2, "
                    f"không đóng/mở hợp lệ tại Depot {self.depot_index}.",
                )
                active_vehicles.append(route)
                continue

            is_standby = (
                len(route) == STANDBY_ROUTE_LENGTH
                and route[0] == self.depot_index
                and route[1] == self.depot_index
            )
            if is_standby:
                standby_vehicles.append(route)
                continue

            active_vehicles.append(route)

            if route[0] != self.depot_index or route[-1] != self.depot_index:
                invalid_terminal_routes.append(r_idx + 1)
                _add_error(
                    ERROR_INVALID_DEPOT_TERMINAL,
                    f"[{ERROR_INVALID_DEPOT_TERMINAL}] Tuyến xe #{r_idx + 1} phải bắt đầu và kết thúc tại "
                    f"Depot {self.depot_index} (nhận đầu={route[0]}, cuối={route[-1]}).",
                )

            interior_pos = [
                pos for pos, node in enumerate(route[1:-1], start=1) if node == self.depot_index
            ]
            if interior_pos:
                interior_depot_routes.append(
                    {"route_index": r_idx + 1, "positions": interior_pos, "route": route}
                )
                _add_error(
                    ERROR_INTERIOR_DEPOT_VISIT,
                    f"[{ERROR_INTERIOR_DEPOT_VISIT}] Tuyến xe #{r_idx + 1} có Depot {self.depot_index} "
                    f"nằm giữa tuyến tại vị trí {interior_pos} (tuyến={route}).",
                )

        # 2. Kiểm tra bao phủ khách hàng (chỉ rõ từng ID trùng, thiếu, lạ)
        visited_customers: List[int] = [
            int(pt)
            for raw_route in routes
            for pt in raw_route
            if int(pt) != self.depot_index
        ]
        seen: Set[int] = set()
        duplicate_set: Set[int] = set()
        for pt in visited_customers:
            if pt in seen:
                duplicate_set.add(pt)
            seen.add(pt)

        duplicate_ids = sorted(duplicate_set)
        missing_ids = sorted(required_points - seen)
        unknown_ids = sorted(seen - required_points)

        if duplicate_ids:
            _add_error(
                ERROR_CUSTOMER_DUPLICATE,
                f"[{ERROR_CUSTOMER_DUPLICATE}] Các điểm thu gom bị phục vụ trùng lặp (>1 lần): {duplicate_ids}.",
            )
        if missing_ids:
            _add_error(
                ERROR_CUSTOMER_MISSING,
                f"[{ERROR_CUSTOMER_MISSING}] Bỏ sót {len(missing_ids)} điểm thu gom chưa phục vụ: {missing_ids}.",
            )
        if unknown_ids:
            _add_error(
                ERROR_UNKNOWN_CUSTOMER_ID,
                f"[{ERROR_UNKNOWN_CUSTOMER_ID}] Xuất hiện ID khách hàng lạ không thuộc bài toán: {unknown_ids}.",
            )

        # 3. Kiểm tra miền giá trị demand của Depot, từng khách hàng và tổng tải từng tuyến
        invalid_demand_ids: List[int] = []
        exceed_single_demand_ids: List[int] = []
        over_capacity_routes: List[Dict[str, Any]] = []

        found_depot, depot_dmd = self._try_get_demand(demands, self.depot_index)
        if found_depot and (np.isnan(depot_dmd) or np.isinf(depot_dmd) or abs(depot_dmd) > ZERO_TOLERANCE):
            _add_error(
                ERROR_INVALID_DEPOT_DEMAND,
                f"[{ERROR_INVALID_DEPOT_DEMAND}] Depot ID={self.depot_index} phải có demand = 0.0 kg (nhận {depot_dmd}).",
            )

        all_checked_customer_ids = sorted(required_points | (seen & required_points))
        for cid in all_checked_customer_ids:
            found, q_val = self._try_get_demand(demands, cid)
            if (not found) or np.isnan(q_val) or np.isinf(q_val) or q_val < 0.0:
                invalid_demand_ids.append(cid)
            elif q_val > q_limit + ZERO_TOLERANCE:
                exceed_single_demand_ids.append(cid)

        if invalid_demand_ids:
            _add_error(
                ERROR_NEGATIVE_OR_NAN_DEMAND,
                f"[{ERROR_NEGATIVE_OR_NAN_DEMAND}] Phát hiện nhu cầu rác âm, thiếu hoặc NaN/Inf tại các điểm ID: {invalid_demand_ids}.",
            )
        if exceed_single_demand_ids:
            _add_error(
                ERROR_DEMAND_EXCEEDS_CAPACITY,
                f"[{ERROR_DEMAND_EXCEEDS_CAPACITY}] Phát hiện điểm đơn lẻ có lượng rác q_i > Q ({q_limit:.2f} kg) "
                f"tại các điểm ID: {exceed_single_demand_ids} (tuyệt đối không tự cắt giảm demand).",
            )

        active_route_loads: List[float] = []
        all_route_loads: List[float] = []
        for r_idx, raw_route in enumerate(routes):
            route = [int(node) for node in raw_route]
            is_standby = (
                len(route) == STANDBY_ROUTE_LENGTH
                and route[0] == self.depot_index
                and route[1] == self.depot_index
            )
            route_load = 0.0
            for pt in route:
                if pt == self.depot_index:
                    continue
                found, q_val = self._try_get_demand(demands, pt)
                if found and np.isfinite(q_val) and q_val >= 0.0:
                    route_load += q_val

            all_route_loads.append(round(route_load, 6))
            if not is_standby:
                active_route_loads.append(round(route_load, 6))

            if route_load > q_limit + ZERO_TOLERANCE:
                over_capacity_routes.append(
                    {
                        "route_index": r_idx + 1,
                        "load_kg": round(route_load, 4),
                        "capacity_kg": q_limit,
                        "excess_kg": round(route_load - q_limit, 4),
                    }
                )
                _add_error(
                    ERROR_OVER_CAPACITY,
                    f"[{ERROR_OVER_CAPACITY}] Tuyến xe #{r_idx + 1} chở {route_load:.2f} kg, "
                    f"vượt sức chứa tối đa Q={q_limit:.2f} kg (vượt {(route_load - q_limit):.2f} kg).",
                )

        # 4. Kiểm tra giới hạn đội xe K: CHỈ đếm xe hoạt động (active_vehicles), không đếm xe [0, 0] standby
        if max_vehicles is not None and len(active_vehicles) > int(max_vehicles):
            _add_error(
                ERROR_FLEET_SIZE_EXCEEDED,
                f"[{ERROR_FLEET_SIZE_EXCEEDED}] Số xe hoạt động thực tế K_active={len(active_vehicles)} "
                f"vượt quá số xe khả dụng K={int(max_vehicles)} (đã tách riêng {len(standby_vehicles)} xe dự phòng [0, 0]).",
            )

        # 5 & 6. Kiểm tra ma trận khoảng cách có hướng (nếu được cung cấp)
        matrix_details: Dict[str, Any] = {}
        if distance_matrix is not None:
            ok_mat, mat_codes, mat_msgs, matrix_details = self.check_directed_distance_matrix(
                routes, distance_matrix
            )
            if not ok_mat:
                for c_code in mat_codes:
                    if c_code not in error_codes:
                        error_codes.append(c_code)
                messages.extend(mat_msgs)

        is_valid = len(error_codes) == 0
        result: Dict[str, Any] = {
            "is_valid": is_valid,
            "status": "VALID" if is_valid else "INVALID",
            "violation_count": len(messages),
            "error_codes": error_codes,
            "messages": messages,
            "active_vehicles": active_vehicles,
            "standby_vehicles": standby_vehicles,
            "active_vehicle_count": len(active_vehicles),
            "standby_vehicle_count": len(standby_vehicles),
            "route_loads": all_route_loads,
            "active_route_loads": active_route_loads,
            "error_details": {
                "missing_customer_ids": missing_ids,
                "duplicate_customer_ids": duplicate_ids,
                "unknown_customer_ids": unknown_ids,
                "invalid_terminal_routes": invalid_terminal_routes,
                "interior_depot_routes": interior_depot_routes,
                "invalid_demand_customer_ids": invalid_demand_ids,
                "demand_exceeds_capacity_customer_ids": exceed_single_demand_ids,
                "over_capacity_routes": over_capacity_routes,
                "matrix_issues": matrix_details,
            },
        }
        self.last_validation_result = result
        return result

    def validate_solution(
        self,
        routes: List[List[int]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        total_customers: Optional[int] = None,
        capacity_q_max: Optional[float] = None,
        max_vehicles: Optional[int] = None,
        distance_matrix: Optional[Union[np.ndarray, List[List[float]]]] = None,
        customer_ids: Optional[List[int]] = None,
        return_dict: bool = False,
    ) -> Union[Tuple[bool, int, List[str]], Dict[str, Any]]:
        """
        Hàm kiểm tra tổng hợp:
        - Khi return_dict=False (mặc định): trả về (is_valid, violation_count, messages) để giữ
          tương thích ngược 100% với bộ kiểm thử cũ và các module gọi kiểu unpack 3 phần tử.
        - Khi return_dict=True: trả về dict chi tiết từ validate_detailed(...) có đủ error_codes,
          active_vehicles, standby_vehicles và error_details theo đúng chuẩn Step 3.
        """
        detailed = self.validate_detailed(
            routes=routes,
            demands=demands,
            total_customers=total_customers,
            capacity_q_max=capacity_q_max,
            max_vehicles=max_vehicles,
            distance_matrix=distance_matrix,
            customer_ids=customer_ids,
        )
        if return_dict:
            return detailed
        return detailed["is_valid"], detailed["violation_count"], detailed["messages"]

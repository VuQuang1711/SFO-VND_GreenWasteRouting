"""
Thuật toán Cơ sở Tham lam Láng giềng Gần nhất (Greedy Nearest Neighbor Baseline — Step 3)
Đề tài: Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO-VND
Quy chuẩn: Step 3 - Công việc 3.8 (phối hợp trace cạnh) & Công việc 3.9 (Greedy baseline làm tuyến "Before")

Nguyên tắc nghiêm ngặt:
1. Giới hạn cứng số xe khả dụng max_vehicles = K: nếu dùng hết K xe mà vẫn còn khách chưa phục vụ,
   trả trạng thái INFEASIBLE kèm lý do và danh sách khách bị sót (tuyệt đối không xóa điểm, không tự tăng K).
2. Quy tắc tie-break tất định: duyệt ứng viên theo sorted(unvisited), khi hai khách có cùng khoảng cách
   d(current, candidate) thì ưu tiên khách có point_id nhỏ hơn.
3. Ma trận có hướng: luôn truy xuất đúng chiều dist_matrix[current_node, candidate], kiểm tra hữu hạn,
   không âm, đường chéo bằng 0; tuyệt đối không fallback sang Haversine hay gán 0 cho cạnh thiếu.
4. Lưu đầy đủ decision_trace (từng bước chọn khách) và per_edge_trace (từng cạnh có hướng + tải tích lũy).
5. Phân biệt rõ K (số xe khả dụng) và K_active (số xe thực sự phục vụ khách); tuyến rỗng [0, 0] là standby.
6. Ghi chú minh bạch: "Before" là nghiệm cơ sở từ thuật toán tham lam, KHÔNG phải lộ trình thực tế của doanh nghiệp.
"""

import time
from typing import List, Dict, Optional, Any, Union
import numpy as np

from ..config import (
    CAPACITY_Q_MAX,
    DEPOT_INDEX,
    EMPTY_FUEL_RATE_L_PER_KM,
    LOAD_FUEL_FACTOR_L_PER_KM_PER_KG,
    EMISSION_FACTOR_CO2_PER_LITER,
    FUEL_PRICE_VND_PER_LITER,
)
from .validator import RouteValidator


BASELINE_BEFORE_NOTE = (
    "Before là nghiệm cơ sở được sinh bởi thuật toán tham lam (Greedy Nearest Neighbor có ràng buộc tải trọng), "
    "chỉ dùng làm mốc tham chiếu kỹ thuật ban đầu, KHÔNG phải tuyến vận hành thực tế của đơn vị thu gom."
)


class GreedyNearestNeighbor:
    """
    Thuật toán Tham lam Láng giềng Gần nhất có Ràng buộc Tải trọng và Số xe (Capacitated Greedy NN).
    Hỗ trợ chạy độc lập trực tiếp từ (distance_matrix, demands) hoặc tích hợp cùng RouteEvaluator / RouteValidator.
    """

    def __init__(
        self,
        evaluator: Optional[Any] = None,
        capacity_q_max: Optional[float] = None,
        depot_index: int = DEPOT_INDEX,
        distance_matrix: Optional[Union[np.ndarray, List[List[float]]]] = None,
        demands: Optional[Union[np.ndarray, List[float], Dict[int, float]]] = None,
        max_vehicles: Optional[int] = None,
        distance_unit: str = "m",
        validator: Optional[Any] = None,
    ):
        self.evaluator = evaluator

        if distance_matrix is not None:
            self.distance_matrix = np.asarray(distance_matrix, dtype=float)
        elif evaluator is not None and hasattr(evaluator, "distance_matrix"):
            self.distance_matrix = np.asarray(evaluator.distance_matrix, dtype=float)
        else:
            raise ValueError("Phải cung cấp distance_matrix hoặc evaluator chứa distance_matrix.")

        if demands is not None:
            self.demands = demands
        elif evaluator is not None and hasattr(evaluator, "demands"):
            self.demands = evaluator.demands
        else:
            raise ValueError("Phải cung cấp demands hoặc evaluator chứa demands.")

        if capacity_q_max is not None:
            self.capacity_q_max = float(capacity_q_max)
        elif evaluator is not None and hasattr(evaluator, "capacity_q_max"):
            self.capacity_q_max = float(evaluator.capacity_q_max)
        else:
            self.capacity_q_max = float(CAPACITY_Q_MAX)

        if self.capacity_q_max <= 0:
            raise ValueError(f"Sức chứa xe capacity_q_max phải > 0 (nhận {self.capacity_q_max}).")

        if max_vehicles is not None:
            self.max_vehicles: Optional[int] = int(max_vehicles)
        elif evaluator is not None and getattr(evaluator, "max_vehicles", None) is not None:
            self.max_vehicles = int(evaluator.max_vehicles)
        else:
            self.max_vehicles = None

        if self.max_vehicles is not None and self.max_vehicles <= 0:
            raise ValueError(f"Giới hạn số xe max_vehicles (K) phải > 0 (nhận {self.max_vehicles}).")

        self.depot_index = int(depot_index)
        self.distance_unit = distance_unit
        self.validator = validator if validator is not None else RouteValidator(self.capacity_q_max, self.depot_index)

    def _get_demand(self, point_id: int) -> float:
        """Truy xuất khối lượng rác an toàn của điểm thu gom."""
        if isinstance(self.demands, dict):
            if point_id in self.demands:
                return float(self.demands[point_id])
            if str(point_id) in self.demands:
                return float(self.demands[str(point_id)])
            raise KeyError(f"Không tìm thấy nhu cầu rác cho point_id={point_id}.")
        return float(self.demands[point_id])

    def _validate_matrix_and_demands(self, customer_ids: List[int]) -> Optional[Dict[str, Any]]:
        """
        Kiểm tra nghiêm ngặt ma trận khoảng cách có hướng và nhu cầu khách hàng trước khi giải:
        - Cấm NaN, khoảng cách âm, đường chéo khác 0 -> ném ValueError ngay lập tức.
        - Cấm cạnh vô cực (Inf) làm cô lập khách khỏi Depot hoặc đơn điểm q_i > Q -> trả trạng thái INFEASIBLE có mã lỗi.
        """
        mat = self.distance_matrix
        if mat.ndim != 2 or mat.shape[0] != mat.shape[1]:
            raise ValueError(f"Ma trận khoảng cách phải là ma trận vuông 2D (nhận shape {mat.shape}).")

        if np.any(np.isnan(mat)):
            bad = np.argwhere(np.isnan(mat))[0]
            raise ValueError(
                f"Lỗi ma trận khoảng cách (NAN_DISTANCE): Phát hiện NaN tại ô ({int(bad[0])}, {int(bad[1])}). "
                f"Tuyệt đối không tự gán bằng 0 hay fallback Haversine!"
            )

        if np.any(mat < 0.0):
            bad = np.argwhere(mat < 0.0)[0]
            raise ValueError(
                f"Lỗi ma trận khoảng cách (NEGATIVE_DISTANCE): Phát hiện giá trị âm tại ô ({int(bad[0])}, {int(bad[1])})."
            )

        diag = np.diag(mat)
        if not np.allclose(diag, 0.0, atol=1e-9):
            bad_idx = [int(i) for i, val in enumerate(diag) if abs(val) > 1e-9]
            raise ValueError(
                f"Lỗi ma trận khoảng cách (INVALID_DIAGONAL): Đường chéo d(i, i) khác 0 tại {bad_idx}."
            )

        n = mat.shape[0]
        if not (0 <= self.depot_index < n):
            raise ValueError(f"Depot index {self.depot_index} nằm ngoài kích thước ma trận {n}x{n}.")

        depot_demand = self._get_demand(self.depot_index)
        if abs(depot_demand) > 1e-9:
            raise ValueError(f"Depot {self.depot_index} phải có demand = 0 (nhận {depot_demand}).")

        for cid in customer_ids:
            if not (0 <= cid < n):
                raise ValueError(f"Khách hàng point_id={cid} nằm ngoài kích thước ma trận {n}x{n}.")
            q_i = self._get_demand(cid)
            if np.isnan(q_i) or np.isinf(q_i) or q_i < 0.0:
                raise ValueError(f"Demand không hợp lệ tại điểm {cid}: {q_i}.")
            if q_i > self.capacity_q_max:
                return {
                    "error_code": "DEMAND_EXCEEDS_CAPACITY",
                    "reason": (
                        f"Bất khả thi đầu vào: Điểm {cid} có lượng rác q={q_i:.1f} kg > sức chứa xe Q={self.capacity_q_max:.1f} kg "
                        f"(không tự cắt giảm demand)."
                    ),
                    "offending_points": [cid],
                }
            if np.isinf(mat[self.depot_index, cid]) or np.isinf(mat[cid, self.depot_index]):
                direction = f"{self.depot_index}->{cid}" if np.isinf(mat[self.depot_index, cid]) else f"{cid}->{self.depot_index}"
                return {
                    "error_code": "UNREACHABLE_EDGE",
                    "reason": (
                        f"Bất khả thi mạng đường: Không có đường đi hữu hạn trên chiều ({direction}) "
                        f"(d = inf; tuyệt đối không thay bằng Haversine hoặc 0)."
                    ),
                    "offending_points": [cid],
                }

        return None

    def build_per_edge_trace(self, routes: List[List[int]]) -> List[Dict[str, Any]]:
        """
        Xây dựng bảng trace chi tiết theo từng cạnh có hướng (u -> v) và tải trọng tích lũy L_uv
        cho toàn bộ các tuyến hoạt động (phối hợp Công việc 3.8).
        """
        mat = self.distance_matrix
        is_benchmark = (
            self.distance_unit == "EUC_2D_int"
            or bool(getattr(self.evaluator, "benchmark_mode", False))
        )
        route_traces: List[Dict[str, Any]] = []

        for r_idx, route in enumerate(routes):
            customers = [int(pt) for pt in route if int(pt) != self.depot_index]
            if not customers:
                continue

            edges: List[Dict[str, Any]] = []
            cumulative_load = 0.0
            route_dist = 0.0
            route_fuel_l = 0.0

            for e_idx in range(len(route) - 1):
                u = int(route[e_idx])
                v = int(route[e_idx + 1])

                if np.isnan(mat[u, v]) or np.isinf(mat[u, v]):
                    raise ValueError(
                        f"UNREACHABLE_EDGE: Cạnh có hướng ({u} -> {v}) không có kết nối hợp lệ ({mat[u, v]})."
                    )

                d_uv = float(mat[u, v])
                d_vu = float(mat[v, u])
                picked_up_u = self._get_demand(u) if u != self.depot_index else 0.0
                if u != self.depot_index:
                    cumulative_load += picked_up_u

                route_dist += d_uv

                edge_entry: Dict[str, Any] = {
                    "edge_seq": e_idx + 1,
                    "from_node": u,
                    "to_node": v,
                    "directed_distance": round(d_uv, 4),
                    "reverse_distance": round(d_vu, 4),
                    "is_asymmetric": bool(abs(d_uv - d_vu) > 1e-9),
                    "picked_up_after_from_kg": round(picked_up_u, 3),
                    "cumulative_load_kg": round(cumulative_load, 3),
                }

                if not is_benchmark:
                    dist_km = d_uv / 1000.0 if self.distance_unit == "m" else d_uv
                    rho_0 = float(getattr(self.evaluator, "empty_fuel_rate", EMPTY_FUEL_RATE_L_PER_KM))
                    beta = float(getattr(self.evaluator, "load_fuel_factor", LOAD_FUEL_FACTOR_L_PER_KM_PER_KG))
                    ef = float(getattr(self.evaluator, "co2_emission_factor", EMISSION_FACTOR_CO2_PER_LITER))
                    p_fuel = float(getattr(self.evaluator, "fuel_price", FUEL_PRICE_VND_PER_LITER))

                    seg_fuel = dist_km * (rho_0 + beta * cumulative_load)
                    seg_co2 = seg_fuel * ef
                    seg_var_cost = seg_fuel * p_fuel
                    route_fuel_l += seg_fuel

                    edge_entry["distance_km"] = round(dist_km, 6)
                    edge_entry["fuel_liters"] = round(seg_fuel, 6)
                    edge_entry["co2_kg"] = round(seg_co2, 6)
                    edge_entry["variable_fuel_cost_vnd"] = round(seg_var_cost, 2)

                edges.append(edge_entry)

            route_summary: Dict[str, Any] = {
                "vehicle_id": r_idx + 1,
                "route": [int(x) for x in route],
                "customer_ids": customers,
                "num_customers": len(customers),
                "route_load_kg": round(cumulative_load, 3),
                "capacity_kg": self.capacity_q_max,
                "utilization_pct": round(cumulative_load / self.capacity_q_max * 100.0, 2),
                "route_distance": round(route_dist, 4),
                "distance_unit": self.distance_unit,
                "edges": edges,
            }
            if not is_benchmark:
                dist_km_total = route_dist / 1000.0 if self.distance_unit == "m" else route_dist
                ef = float(getattr(self.evaluator, "co2_emission_factor", EMISSION_FACTOR_CO2_PER_LITER))
                p_fuel = float(getattr(self.evaluator, "fuel_price", FUEL_PRICE_VND_PER_LITER))
                route_summary["route_distance_km"] = round(dist_km_total, 6)
                route_summary["route_fuel_liters"] = round(route_fuel_l, 6)
                route_summary["route_co2_kg"] = round(route_fuel_l * ef, 6)
                route_summary["route_variable_fuel_cost_vnd"] = round(route_fuel_l * p_fuel, 2)

            route_traces.append(route_summary)

        return route_traces

    def solve(
        self,
        total_customers: Optional[int] = None,
        customer_ids: Optional[List[int]] = None,
        max_vehicles: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Thực thi thuật toán Greedy Nearest Neighbor có ràng buộc tải trọng và trần số xe K:
        - Bắt đầu tại Depot 0, ở mỗi bước xét các khách chưa phục vụ đủ tải còn lại theo sorted(unvisited).
        - Chọn khách có d(current_node, candidate) nhỏ nhất; nếu bằng nhau ưu tiên point_id nhỏ nhất.
        - Khi không còn khách nào vừa tải còn lại của xe hiện tại, khép tuyến về Depot 0.
        - Nếu đã dùng hết K xe mà vẫn còn khách chưa phục vụ -> trả status='INFEASIBLE', không xóa điểm, không tự tăng K.
        """
        start_time = time.perf_counter()

        k_limit = int(max_vehicles) if max_vehicles is not None else self.max_vehicles
        if k_limit is not None and k_limit <= 0:
            raise ValueError(f"Số xe khả dụng K phải > 0 (nhận {k_limit}).")

        if customer_ids is not None:
            ordered_customers = sorted(int(c) for c in customer_ids if int(c) != self.depot_index)
        elif total_customers is not None:
            ordered_customers = list(range(1, int(total_customers) + 1))
        else:
            ordered_customers = sorted(
                int(i) for i in range(self.distance_matrix.shape[0]) if int(i) != self.depot_index
            )

        num_customers = len(ordered_customers)

        # Kiểm tra đầu vào trước khi chạy
        precheck_err = self._validate_matrix_and_demands(ordered_customers)
        if precheck_err is not None:
            runtime = time.perf_counter() - start_time
            return {
                "algorithm": "Greedy Nearest Neighbor (Baseline Before)",
                "baseline_note": BASELINE_BEFORE_NOTE,
                "status": "INFEASIBLE",
                "is_valid": False,
                "error_codes": [precheck_err["error_code"]],
                "infeasible_reason": precheck_err["reason"],
                "unserved_customers": ordered_customers,
                "routes": [],
                "max_vehicles": k_limit,
                "active_vehicle_count": 0,
                "standby_vehicle_count": k_limit if k_limit is not None else 0,
                "total_load_kg": 0.0,
                "total_distance": 0.0,
                "total_distance_km": 0.0,
                "distance_unit": self.distance_unit,
                "fitness": float("inf"),
                "decision_trace": [],
                "per_edge_trace": [],
                "violation_count": 1,
                "validation_messages": [precheck_err["reason"]],
                "runtime_seconds": runtime,
            }

        dist_matrix = self.distance_matrix
        unvisited = set(ordered_customers)
        routes: List[List[int]] = []
        decision_trace: List[Dict[str, Any]] = []
        step_counter = 0

        while unvisited:
            # Kiểm tra giới hạn số xe khả dụng K TRƯỚC KHI mở xe mới
            if k_limit is not None and len(routes) >= k_limit:
                break

            vehicle_id = len(routes) + 1
            current_route = [self.depot_index]
            current_load = 0.0
            current_node = self.depot_index

            while unvisited:
                remaining_before = round(self.capacity_q_max - current_load, 6)
                feasible_candidates: List[Dict[str, Any]] = []

                best_next_node: Optional[int] = None
                best_distance = float("inf")
                tied_candidates: List[int] = []

                # Duyệt tất định theo ID tăng dần -> tự động ưu tiên point_id nhỏ hơn khi bằng khoảng cách
                for candidate in sorted(unvisited):
                    cand_demand = self._get_demand(candidate)
                    if current_load + cand_demand <= self.capacity_q_max + 1e-9:
                        d_uv = float(dist_matrix[current_node, candidate])
                        d_back = float(dist_matrix[candidate, self.depot_index])
                        if np.isfinite(d_uv) and np.isfinite(d_back):
                            feasible_candidates.append(
                                {
                                    "point_id": candidate,
                                    "demand_kg": round(cand_demand, 3),
                                    "directed_distance": round(d_uv, 4),
                                }
                            )
                            if d_uv < best_distance - 1e-12:
                                best_distance = d_uv
                                best_next_node = candidate
                                tied_candidates = []
                            elif abs(d_uv - best_distance) <= 1e-12:
                                tied_candidates.append(candidate)

                step_counter += 1
                if best_next_node is not None:
                    chosen_q = self._get_demand(best_next_node)
                    current_route.append(best_next_node)
                    current_load += chosen_q
                    unvisited.remove(best_next_node)
                    remaining_after = round(self.capacity_q_max - current_load, 6)

                    # Sắp xếp top 5 ứng viên gần nhất để bảng trace gọn, rõ ràng
                    top_cands = sorted(
                        feasible_candidates, key=lambda x: (x["directed_distance"], x["point_id"])
                    )[:5]

                    if tied_candidates:
                        reason = (
                            f"Tie-break tất định: d({current_node}->{best_next_node}) = {best_distance:.2f} "
                            f"bằng với nút {tied_candidates}, chọn ID nhỏ nhất {best_next_node} "
                            f"(q={chosen_q:.1f} kg <= tải trống {remaining_before:.1f} kg)."
                        )
                    else:
                        reason = (
                            f"Gần nhất theo chiều có hướng d({current_node}->{best_next_node}) = {best_distance:.2f} "
                            f"trong {len(feasible_candidates)} ứng viên đủ tải "
                            f"(q={chosen_q:.1f} kg <= tải trống {remaining_before:.1f} kg)."
                        )

                    decision_trace.append(
                        {
                            "step": step_counter,
                            "vehicle_id": vehicle_id,
                            "current_node": current_node,
                            "feasible_candidate_count": len(feasible_candidates),
                            "top_feasible_candidates": top_cands,
                            "chosen_node": best_next_node,
                            "chosen_distance": round(best_distance, 4),
                            "chosen_demand_kg": round(chosen_q, 3),
                            "load_after_kg": round(current_load, 3),
                            "remaining_capacity_before_kg": round(remaining_before, 3),
                            "remaining_capacity_after_kg": round(remaining_after, 3),
                            "tie_break_used": bool(len(tied_candidates) > 0),
                            "reason": reason,
                        }
                    )
                    current_node = best_next_node
                else:
                    # Không còn ứng viên nào thỏa tải còn lại (hoặc có đường đi hữu hạn) -> khép tuyến về Depot
                    d_return = float(dist_matrix[current_node, self.depot_index])
                    min_rem_q = min(self._get_demand(c) for c in unvisited)
                    decision_trace.append(
                        {
                            "step": step_counter,
                            "vehicle_id": vehicle_id,
                            "current_node": current_node,
                            "feasible_candidate_count": 0,
                            "top_feasible_candidates": [],
                            "chosen_node": self.depot_index,
                            "chosen_distance": round(d_return, 4),
                            "chosen_demand_kg": 0.0,
                            "load_after_kg": round(current_load, 3),
                            "remaining_capacity_before_kg": round(remaining_before, 3),
                            "remaining_capacity_after_kg": round(remaining_before, 3),
                            "tie_break_used": False,
                            "reason": (
                                f"Không còn khách chưa phục vụ nào vừa tải trống {remaining_before:.1f} kg "
                                f"(nhỏ nhất trong {len(unvisited)} khách còn lại là {min_rem_q:.1f} kg) "
                                f"-> Khép tuyến quay về Depot {self.depot_index} (d={d_return:.2f})."
                            ),
                        }
                    )
                    break

            # Nếu ngay từ Depot mà không mở được điểm nào (do đứt đường nối mọi điểm còn lại), thoát để báo INFEASIBLE
            if len(current_route) == 1:
                break

            current_route.append(self.depot_index)
            routes.append(current_route)

        total_runtime = time.perf_counter() - start_time
        per_edge_trace = self.build_per_edge_trace(routes)

        active_vehicle_count = sum(
            1 for r in routes if any(int(pt) != self.depot_index for pt in r)
        )
        standby_vehicle_count = (
            max(0, k_limit - active_vehicle_count) if k_limit is not None else 0
        )

        total_load_kg = round(sum(rt["route_load_kg"] for rt in per_edge_trace), 3)
        total_distance = round(sum(rt["route_distance"] for rt in per_edge_trace), 4)
        is_benchmark = (
            self.distance_unit == "EUC_2D_int"
            or bool(getattr(self.evaluator, "benchmark_mode", False))
        )
        total_distance_km = (
            round(total_distance / 1000.0, 6)
            if (not is_benchmark and self.distance_unit == "m")
            else total_distance
        )

        # Trường hợp hết K xe mà vẫn còn khách chưa phục vụ -> INFEASIBLE
        if unvisited:
            unserved_sorted = sorted(unvisited)
            unserved_load = round(sum(self._get_demand(c) for c in unserved_sorted), 3)
            infeasible_msg = (
                f"INFEASIBLE (Greedy Nearest Neighbor): Đã sử dụng hết K={k_limit} xe khả dụng "
                f"(tải đã gom {total_load_kg:.1f} kg) nhưng vẫn còn sót {len(unserved_sorted)} khách hàng "
                f"chưa phục vụ {unserved_sorted} (còn {unserved_load:.1f} kg). "
                f"Tuyệt đối không tự ý xóa khách hàng hoặc tự tăng số xe K."
            )
            return {
                "algorithm": "Greedy Nearest Neighbor (Baseline Before)",
                "baseline_note": BASELINE_BEFORE_NOTE,
                "status": "INFEASIBLE",
                "is_valid": False,
                "error_codes": ["FLEET_EXCEEDED_OR_UNSERVED_CUSTOMERS"],
                "infeasible_reason": infeasible_msg,
                "unserved_customers": unserved_sorted,
                "routes": routes,
                "max_vehicles": k_limit,
                "active_vehicle_count": active_vehicle_count,
                "standby_vehicle_count": standby_vehicle_count,
                "total_load_kg": total_load_kg,
                "total_distance": total_distance,
                "total_distance_km": total_distance_km,
                "distance_unit": self.distance_unit,
                "fitness": float("inf"),
                "decision_trace": decision_trace,
                "per_edge_trace": per_edge_trace,
                "violation_count": 1,
                "validation_messages": [infeasible_msg],
                "runtime_seconds": total_runtime,
            }

        # Hậu kiểm độc lập qua Validator (hỗ trợ cả giao diện tuple hiện tại và dict mới của Nhiệm vụ 3)
        val_out = self._run_validator(routes, num_customers, ordered_customers, k_limit)
        is_valid = val_out["is_valid"]
        error_codes = val_out["error_codes"]
        messages = val_out["messages"]

        # Đánh giá qua Evaluator nếu có
        metrics: Dict[str, Any] = {}
        fitness_val = total_distance if is_benchmark else float("nan")
        total_fuel_l = round(sum(rt.get("route_fuel_liters", 0.0) for rt in per_edge_trace), 6)
        total_co2_kg = round(sum(rt.get("route_co2_kg", 0.0) for rt in per_edge_trace), 6)
        fuel_cost_vnd = round(sum(rt.get("route_variable_fuel_cost_vnd", 0.0) for rt in per_edge_trace), 2)
        fixed_cost_vnd = 0.0
        total_cost_vnd = fuel_cost_vnd
        carbon_cost_vnd = 0.0
        f_ward_normalized = None

        if self.evaluator is not None and is_valid:
            metrics = self.evaluator.evaluate_solution(routes)
            fitness_val = float(metrics.get("fitness", fitness_val))
            eval_unit = getattr(self.evaluator, "distance_unit", None)
            if "total_fuel_liters" in metrics and (eval_unit == self.distance_unit or self.distance_unit != "m"):
                total_fuel_l = float(metrics["total_fuel_liters"])
                total_co2_kg = float(metrics["total_co2_kg"])
                fuel_cost_vnd = float(metrics.get("fuel_cost_vnd", fuel_cost_vnd))
                fixed_cost_vnd = float(metrics.get("fixed_cost_vnd", 0.0))
                total_cost_vnd = float(metrics.get("total_cost_vnd", fuel_cost_vnd + fixed_cost_vnd))
                carbon_cost_vnd = float(metrics.get("carbon_cost_vnd", 0.0))
                f_ward_normalized = metrics.get("f_ward_normalized")
        elif not is_valid:
            fitness_val = float("inf")

        return {
            "algorithm": "Greedy Nearest Neighbor (Baseline Before)",
            "baseline_note": BASELINE_BEFORE_NOTE,
            "status": "FEASIBLE" if is_valid else "INFEASIBLE",
            "is_valid": is_valid,
            "error_codes": error_codes,
            "infeasible_reason": None if is_valid else "; ".join(messages),
            "unserved_customers": [],
            "routes": routes,
            "max_vehicles": k_limit,
            "active_vehicle_count": active_vehicle_count,
            "standby_vehicle_count": standby_vehicle_count,
            "total_load_kg": total_load_kg,
            "total_distance": total_distance,
            "total_distance_km": total_distance_km,
            "distance_unit": self.distance_unit,
            "total_fuel_liters": 0.0 if is_benchmark else total_fuel_l,
            "total_co2_kg": 0.0 if is_benchmark else total_co2_kg,
            "fuel_cost_vnd": 0.0 if is_benchmark else fuel_cost_vnd,
            "fixed_cost_vnd": 0.0 if is_benchmark else fixed_cost_vnd,
            "total_cost_vnd": 0.0 if is_benchmark else total_cost_vnd,
            "carbon_cost_vnd": 0.0 if is_benchmark else carbon_cost_vnd,
            "f_ward_normalized": None if is_benchmark else f_ward_normalized,
            "fitness": fitness_val,
            "metrics": metrics,
            "decision_trace": decision_trace,
            "per_edge_trace": per_edge_trace,
            "violation_count": len(messages) if not is_valid else 0,
            "validation_messages": messages,
            "runtime_seconds": total_runtime,
        }

    def _run_validator(
        self,
        routes: List[List[int]],
        num_customers: int,
        customer_ids: List[int],
        k_limit: Optional[int],
    ) -> Dict[str, Any]:
        """Gọi RouteValidator tương thích cả chữ ký hiện tại và chữ ký nâng cấp của Nhiệm vụ 3."""
        try:
            # Thử truyền thêm distance_matrix / customer_ids nếu Validator của Hiền đã nâng cấp
            import inspect

            sig = inspect.signature(self.validator.validate_solution)
            kwargs: Dict[str, Any] = {
                "routes": routes,
                "demands": self.demands,
                "total_customers": num_customers,
                "capacity_q_max": self.capacity_q_max,
                "max_vehicles": k_limit,
            }
            if "distance_matrix" in sig.parameters:
                kwargs["distance_matrix"] = self.distance_matrix
            if "customer_ids" in sig.parameters:
                kwargs["customer_ids"] = customer_ids
            res = self.validator.validate_solution(**kwargs)
        except Exception as exc:
            return {"is_valid": False, "error_codes": ["VALIDATOR_ERROR"], "messages": [str(exc)]}

        if isinstance(res, dict):
            return {
                "is_valid": bool(res.get("is_valid", False)),
                "error_codes": list(res.get("error_codes", [])),
                "messages": list(res.get("messages", res.get("errors", []))),
            }
        if isinstance(res, tuple) and len(res) >= 3:
            ok, _, msgs = res[0], res[1], res[2]
            return {
                "is_valid": bool(ok),
                "error_codes": [] if ok else ["VALIDATION_FAILED"],
                "messages": list(msgs),
            }
        return {"is_valid": bool(res), "error_codes": [], "messages": []}

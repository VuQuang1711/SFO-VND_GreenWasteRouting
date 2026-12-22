"""
Module Đánh giá Hàm Mục tiêu & Phát thải CO2 ước tính (Evaluator Module — Step 3)
Đề tài: Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO-VND
Phạm vi:
- Chế độ đối chứng Benchmark CVRPLIB (benchmark_mode=True): Tính tổng khoảng cách chuẩn CVRPLIB (EUC_2D nguyên),
  không tính nhiên liệu/CO2/tiền, không trộn thang đo với dữ liệu phường.
- Chế độ đánh giá Xanh cấp phường (benchmark_mode=False): Dùng mô hình nhiên liệu tuyến tính giản lược phụ thuộc
  tải trọng tích lũy L_ij trên từng cạnh (d_ij/1000 khi distance_unit='m'), ước tính CO2,
  chi phí nhiên liệu + chi phí cố định c_fixed * K_active, và hàm mục tiêu tổng hợp chuẩn hóa
  F_ward = lambda * (C/C_ref) + (1 - lambda) * (E/E_ref).
- Bắt buộc kiểm tra hợp lệ qua RouteValidator trước khi tính fitness:
  nếu invalid thì gán is_valid=False, lưu mã lỗi và trả fitness = +inf.
"""

from typing import List, Dict, Union, Any, Optional
import numpy as np

from ..config import (
    DEPOT_INDEX,
    EMPTY_FUEL_RATE_L_PER_KM,
    LOAD_FUEL_FACTOR_L_PER_KM_PER_KG,
    EMISSION_FACTOR_CO2_PER_LITER,
    FUEL_PRICE_VND_PER_LITER,
    CARBON_COST_VND_PER_KG,
    FIXED_VEHICLE_COST_VND,
    DEFAULT_LAMBDA_WEIGHT,
    WARD_REF_COST_VND,
    WARD_REF_EMISSION_KG_CO2,
    PENALTY_WEIGHT,
    CAPACITY_Q_MAX,
)
from .validator import RouteValidator


class RouteEvaluator:
    """
    Bộ đánh giá chất lượng nghiệm định tuyến (Step 3 — 2 chế độ tách biệt).
    """

    def __init__(
        self,
        distance_matrix: Union[np.ndarray, List[List[float]]],
        demands: Union[np.ndarray, List[float], Dict[int, float]],
        capacity_q_max: float = CAPACITY_Q_MAX,
        depot_index: int = DEPOT_INDEX,
        empty_fuel_rate: float = EMPTY_FUEL_RATE_L_PER_KM,
        load_fuel_factor: float = LOAD_FUEL_FACTOR_L_PER_KM_PER_KG,
        co2_emission_factor: float = EMISSION_FACTOR_CO2_PER_LITER,
        fuel_price: float = FUEL_PRICE_VND_PER_LITER,
        carbon_cost: float = CARBON_COST_VND_PER_KG,
        fixed_vehicle_cost: float = FIXED_VEHICLE_COST_VND,
        penalty_weight: float = PENALTY_WEIGHT,
        benchmark_mode: bool = False,
        max_vehicles: Optional[int] = None,
        distance_unit: str = "km",
        c_ref: Optional[float] = None,
        e_ref: Optional[float] = None,
        lambda_weight: float = DEFAULT_LAMBDA_WEIGHT,
    ):
        self.distance_matrix = np.asarray(distance_matrix, dtype=float)
        if self.distance_matrix.ndim != 2 or self.distance_matrix.shape[0] != self.distance_matrix.shape[1]:
            raise ValueError(
                f"Lỗi ma trận: Ma trận khoảng cách phải là ma trận vuông 2 chiều, nhận shape {self.distance_matrix.shape}."
            )

        unit_norm = str(distance_unit).strip().lower()
        if unit_norm not in ("m", "km"):
            raise ValueError(
                f"Tham số distance_unit không hợp lệ: '{distance_unit}'. Chỉ chấp nhận tường minh 'm' hoặc 'km'."
            )
        self.distance_unit = unit_norm
        self.distance_scale_to_km = 0.001 if self.distance_unit == "m" else 1.0

        self.demands = demands
        self.capacity_q_max = float(capacity_q_max)
        self.depot_index = int(depot_index)
        self.empty_fuel_rate = float(empty_fuel_rate)
        self.load_fuel_factor = float(load_fuel_factor)
        self.co2_emission_factor = float(co2_emission_factor)
        self.fuel_price = float(fuel_price)
        self.carbon_cost = float(carbon_cost)
        self.fixed_vehicle_cost = float(fixed_vehicle_cost)
        self.penalty_weight = float(penalty_weight)
        self.benchmark_mode = bool(benchmark_mode)
        self.max_vehicles = int(max_vehicles) if max_vehicles is not None else None
        self.c_ref = float(c_ref) if c_ref is not None else None
        self.e_ref = float(e_ref) if e_ref is not None else None
        self.lambda_weight = float(lambda_weight)

        if self.c_ref is not None and self.c_ref <= 0.0:
            raise ValueError(f"Mốc tham chiếu c_ref phải > 0 (nhận {self.c_ref}).")
        if self.e_ref is not None and self.e_ref <= 0.0:
            raise ValueError(f"Mốc tham chiếu e_ref phải > 0 (nhận {self.e_ref}).")
        if not (0.0 <= self.lambda_weight <= 1.0):
            raise ValueError(f"Trọng số lambda_weight phải nằm trong [0, 1] (nhận {self.lambda_weight}).")

        self.validator = RouteValidator(
            capacity_q_max=self.capacity_q_max,
            depot_index=self.depot_index,
        )

    def _get_demand(self, point_id: int) -> float:
        if isinstance(self.demands, dict):
            return float(self.demands.get(point_id, 0.0))
        return float(self.demands[point_id])

    def _infer_total_customers(self) -> int:
        if isinstance(self.demands, dict):
            return sum(1 for k in self.demands.keys() if int(k) != self.depot_index)
        return max(0, len(self.demands) - 1)

    def _infer_customer_ids(self) -> Optional[List[int]]:
        if isinstance(self.demands, dict):
            return sorted(int(k) for k in self.demands.keys() if int(k) != self.depot_index)
        return None

    def evaluate_route(self, route: List[int]) -> Dict[str, Any]:
        """
        Đánh giá chi tiết từng cạnh (edge_breakdown) cho một tuyến xe đơn lẻ:
        Ví dụ 0 -> A -> B -> 0:
        - Cạnh 0 -> A chở L = 0 kg
        - Cạnh A -> B chở L = q_A kg
        - Cạnh B -> 0 chở L = q_A + q_B kg
        """
        if not route or len(route) < 2:
            return {
                "route": list(route) if route else [],
                "distance": 0.0,
                "distance_km": 0.0,
                "distance_m": 0.0,
                "fuel_liters": 0.0,
                "co2_kg": 0.0,
                "variable_cost_vnd": 0.0,
                "total_load_kg": 0.0,
                "overload_kg": 0.0,
                "edge_breakdown": [],
            }

        total_distance_raw = 0.0
        total_distance_km = 0.0
        total_fuel = 0.0
        current_load = 0.0
        edge_breakdown: List[Dict[str, Any]] = []

        for i in range(len(route) - 1):
            u = int(route[i])
            v = int(route[i + 1])

            dist_raw = float(self.distance_matrix[u, v])
            dist_km = dist_raw * self.distance_scale_to_km

            load_before = current_load
            picked_up = self._get_demand(u) if u != self.depot_index else 0.0
            current_load = load_before + picked_up

            fuel_rate = self.empty_fuel_rate + self.load_fuel_factor * current_load
            seg_fuel = 0.0 if self.benchmark_mode else (dist_km * fuel_rate)
            seg_co2 = 0.0 if self.benchmark_mode else (seg_fuel * self.co2_emission_factor)
            seg_var_cost = 0.0 if self.benchmark_mode else (seg_fuel * self.fuel_price)

            total_distance_raw += dist_raw
            total_distance_km += dist_km
            total_fuel += seg_fuel

            edge_breakdown.append({
                "from": u,
                "to": v,
                "distance_raw": dist_raw,
                "distance_km": dist_km,
                "load_before_kg": load_before,
                "picked_up_kg": picked_up,
                "load_kg": current_load,
                "fuel_rate_l_per_km": 0.0 if self.benchmark_mode else fuel_rate,
                "fuel_liters": seg_fuel,
                "co2_kg": seg_co2,
                "variable_cost_vnd": seg_var_cost,
            })

        total_load = current_load
        overload = max(0.0, total_load - self.capacity_q_max)
        co2_emitted = 0.0 if self.benchmark_mode else (total_fuel * self.co2_emission_factor)
        var_cost = 0.0 if self.benchmark_mode else (total_fuel * self.fuel_price)

        return {
            "route": [int(x) for x in route],
            "distance": total_distance_raw if self.benchmark_mode else total_distance_km,
            "distance_raw": total_distance_raw,
            "distance_km": total_distance_km,
            "distance_m": total_distance_km * 1000.0,
            "fuel_liters": total_fuel,
            "co2_kg": co2_emitted,
            "variable_cost_vnd": var_cost,
            "total_load_kg": total_load,
            "overload_kg": overload,
            "edge_breakdown": edge_breakdown,
        }

    def evaluate_solution(self, routes: List[List[int]]) -> Dict[str, Any]:
        """
        Kiểm định qua RouteValidator trước, sau đó đánh giá tổng hợp toàn bộ tập tuyến.
        Nếu invalid -> is_valid=False, is_feasible=False, fitness=+inf (không cộng penalty hữu hạn).
        """
        total_customers = self._infer_total_customers()
        customer_ids = self._infer_customer_ids()
        val_res = self.validator.validate_detailed(
            routes=routes,
            demands=self.demands,
            total_customers=total_customers,
            capacity_q_max=self.capacity_q_max,
            max_vehicles=self.max_vehicles,
            distance_matrix=self.distance_matrix,
            customer_ids=customer_ids,
        )

        if not val_res["is_valid"]:
            return {
                "fitness": float("inf"),
                "f_ward_normalized": float("inf"),
                "is_valid": False,
                "is_feasible": False,
                "error_codes": val_res["error_codes"],
                "validation_messages": val_res["messages"],
                "active_vehicles": val_res["active_vehicle_count"],
                "standby_vehicles": val_res["standby_vehicle_count"],
                "total_distance_km": float("inf"),
                "total_distance_m": float("inf"),
                "total_fuel_liters": float("inf"),
                "total_co2_kg": float("inf"),
                "fuel_cost_vnd": float("inf"),
                "fixed_cost_vnd": float("inf"),
                "total_cost_vnd": float("inf"),
                "carbon_cost_vnd": float("inf"),
                "penalty_cost_vnd": float("inf"),
                "capacity_utilization_pct": 0.0,
                "route_details": [],
            }

        total_distance_raw = 0.0
        total_distance_km = 0.0
        total_fuel = 0.0
        total_co2 = 0.0
        total_load = 0.0
        active_vehicles = 0
        route_details = []

        for r in val_res["active_vehicles"]:
            active_vehicles += 1
            metrics = self.evaluate_route(r)
            total_distance_raw += metrics["distance_raw"]
            total_distance_km += metrics["distance_km"]
            total_fuel += metrics["fuel_liters"]
            total_co2 += metrics["co2_kg"]
            total_load += metrics["total_load_kg"]
            route_details.append(metrics)

        if self.benchmark_mode:
            fuel_cost = 0.0
            fixed_cost = 0.0
            carbon_cost = 0.0
            total_cost = 0.0
            f_ward_normalized = None
            fitness = total_distance_raw
        else:
            fuel_cost = total_fuel * self.fuel_price
            fixed_cost = active_vehicles * self.fixed_vehicle_cost
            carbon_cost = total_co2 * self.carbon_cost
            total_cost = fuel_cost + fixed_cost
            c_ref_eff = self.c_ref if self.c_ref is not None else WARD_REF_COST_VND
            e_ref_eff = self.e_ref if self.e_ref is not None else WARD_REF_EMISSION_KG_CO2
            f_ward_normalized = (
                self.lambda_weight * (total_cost / c_ref_eff)
                + (1.0 - self.lambda_weight) * (total_co2 / e_ref_eff)
            )
            if self.c_ref is not None and self.e_ref is not None:
                fitness = f_ward_normalized
            else:
                fitness = total_cost + carbon_cost

        max_possible_load = active_vehicles * self.capacity_q_max
        capacity_utilization = (total_load / max_possible_load * 100.0) if max_possible_load > 0 else 0.0

        return {
            "fitness": float(fitness),
            "f_ward_normalized": float(f_ward_normalized) if f_ward_normalized is not None else None,
            "is_valid": True,
            "is_feasible": True,
            "error_codes": [],
            "validation_messages": [],
            "total_distance_raw": total_distance_raw,
            "total_distance_km": total_distance_km,
            "total_distance_m": total_distance_km * 1000.0,
            "total_fuel_liters": total_fuel,
            "total_co2_kg": total_co2,
            "fuel_cost_vnd": fuel_cost,
            "fixed_cost_vnd": fixed_cost,
            "total_cost_vnd": total_cost,
            "carbon_cost_vnd": carbon_cost,
            "penalty_cost_vnd": 0.0,
            "active_vehicles": active_vehicles,
            "standby_vehicles": val_res["standby_vehicle_count"],
            "capacity_utilization_pct": capacity_utilization,
            "route_details": route_details,
        }

    def calculate_fitness(self, routes: List[List[int]]) -> float:
        result = self.evaluate_solution(routes)
        return float(result["fitness"])

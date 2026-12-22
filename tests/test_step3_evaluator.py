"""
Bộ Kiểm thử Step 3 — Evaluator & Mô hình Chi phí/CO₂ (T11, T12)
Kiểm tra:
- T11: Cộng tay tải trọng tích lũy L_ij theo từng cạnh; Fuel/CO2 thay đổi khi đảo thứ tự thu gom.
- T12: Quy đổi tường minh mét <-> km (hệ số 1.000), không tự đoán bằng np.mean > 50,
       kiểm tra invalid route trả is_valid=False và fitness=+inf,
       và kiểm tra benchmark_mode=True không tính Fuel/CO2/Cost.
"""

import os
import sys
import pytest
import numpy as np

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.config import (
    EMPTY_FUEL_RATE_L_PER_KM,
    LOAD_FUEL_FACTOR_L_PER_KM_PER_KG,
    EMISSION_FACTOR_CO2_PER_LITER,
    FUEL_PRICE_VND_PER_LITER,
    FIXED_VEHICLE_COST_VND,
    DEFAULT_LAMBDA_WEIGHT,
    WARD_REF_COST_VND,
    WARD_REF_EMISSION_KG_CO2,
)
from src.core.data_loader import DataLoader
from src.core.evaluator import RouteEvaluator
from src.core.greedy_baseline import GreedyNearestNeighbor


def test_T11_edge_breakdown_cumulative_load_and_reverse_order():
    """
    T11: Kiểm chứng độc lập từng cạnh trên tuyến Toy XE_01:
    Thuận: 0 -> 1 -> 2 -> 3 -> 4 -> 0 (d_total = 98.12 m = 0.09812 km)
    Đảo ngược: 0 -> 4 -> 3 -> 2 -> 1 -> 0
    Chứng minh:
    - Cạnh 0 -> u có tải L = 0 kg.
    - Mỗi cạnh tiếp theo cộng dồn demand của điểm xuất phát u.
    - Tổng Fuel/CO2 thay đổi khi đảo thứ tự thu gom dù tổng quãng đường đối xứng giống nhau.
    """
    toy = DataLoader().load_toy_instance()
    mat = toy["distance_matrix"]
    demands = toy["demands"]

    ev = RouteEvaluator(
        distance_matrix=mat,
        demands=demands,
        capacity_q_max=toy["capacity_q_max"],
        depot_index=toy["depot_index"],
        distance_unit="m",
        benchmark_mode=False,
    )

    fwd_route = [0, 1, 2, 3, 4, 0]
    rev_route = [0, 4, 3, 2, 1, 0]

    # 1. Toy XE_01: Tính tay độc lập từng cạnh cho tuyến thuận vs đảo ngược
    hand_load = 0.0
    hand_fuel = 0.0
    hand_dist_m = 0.0
    for i in range(len(fwd_route) - 1):
        u, v = fwd_route[i], fwd_route[i + 1]
        d_m = float(mat[u, v])
        d_km = d_m / 1000.0
        if u != 0:
            hand_load += float(demands[u])
        hand_dist_m += d_m
        hand_fuel += d_km * (EMPTY_FUEL_RATE_L_PER_KM + LOAD_FUEL_FACTOR_L_PER_KM_PER_KG * hand_load)

    hand_co2 = hand_fuel * EMISSION_FACTOR_CO2_PER_LITER
    hand_var_cost = hand_fuel * FUEL_PRICE_VND_PER_LITER

    res_fwd = ev.evaluate_route(fwd_route)
    res_rev = ev.evaluate_route(rev_route)

    assert len(res_fwd["edge_breakdown"]) == 5
    assert res_fwd["edge_breakdown"][0]["load_kg"] == 0.0
    assert res_fwd["distance_m"] == pytest.approx(hand_dist_m, abs=1e-9)
    assert res_fwd["distance_km"] == pytest.approx(hand_dist_m / 1000.0, abs=1e-9)
    assert res_fwd["fuel_liters"] == pytest.approx(hand_fuel, abs=1e-12)
    assert res_fwd["co2_kg"] == pytest.approx(hand_co2, abs=1e-12)
    assert res_fwd["variable_cost_vnd"] == pytest.approx(hand_var_cost, abs=1e-9)

    # Cùng quãng đường đối xứng trên Toy nhưng đảo thứ tự làm thay đổi tải tích lũy -> Fuel/CO2 khác nhau
    assert res_rev["distance_m"] == pytest.approx(res_fwd["distance_m"], abs=1e-9)
    assert abs(res_rev["fuel_liters"] - res_fwd["fuel_liters"]) > 1e-6
    assert abs(res_rev["co2_kg"] - res_fwd["co2_kg"]) > 1e-6

    # 2. Phường Tây Thạnh XE_03 (7 chặng) & cặp tuyến bất đối xứng 0->1->2->0 vs 0->2->1->0 & đánh đổi R_A vs R_B
    ward = DataLoader().load_case_study()
    ev_ward = RouteEvaluator(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        depot_index=ward["depot_index"],
        max_vehicles=ward["fleet_k"],
        distance_unit="m",
        benchmark_mode=False,
        c_ref=WARD_REF_COST_VND,
        e_ref=WARD_REF_EMISSION_KG_CO2,
        lambda_weight=DEFAULT_LAMBDA_WEIGHT,
    )

    xe03_route = [0, 45, 46, 47, 48, 49, 50, 0]
    res_xe03 = ev_ward.evaluate_route(xe03_route)
    assert len(res_xe03["edge_breakdown"]) == 7
    assert res_xe03["total_load_kg"] == pytest.approx(395.0, abs=1e-9)
    assert res_xe03["distance_m"] == pytest.approx(7969.2, abs=1e-6)
    assert res_xe03["fuel_liters"] == pytest.approx(1.01627234, abs=1e-8)
    assert res_xe03["co2_kg"] == pytest.approx(2.72360987, abs=1e-8)
    assert res_xe03["variable_cost_vnd"] == pytest.approx(22866.12765, abs=1e-4)

    # Tuyến 0->1->2->0 dài hơn 0->2->1->0 là +16.5 m nhưng gom điểm nhẹ (35 kg) trước điểm nặng (100 kg) nên ít Fuel/CO2 hơn
    r_light_first = ev_ward.evaluate_route([0, 1, 2, 0])
    r_heavy_first = ev_ward.evaluate_route([0, 2, 1, 0])
    assert r_light_first["distance_m"] - r_heavy_first["distance_m"] == pytest.approx(16.5, abs=1e-6)
    assert r_light_first["fuel_liters"] < r_heavy_first["fuel_liters"]
    assert r_light_first["co2_kg"] < r_heavy_first["co2_kg"]

    # Đánh đổi thực nghiệm Chi phí C(R) và Phát thải E(R) khi tách tuyến Greedy từ 3 xe (R_A) sang 4 xe (R_B)
    g_ward = GreedyNearestNeighbor(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        max_vehicles=ward["fleet_k"],
        depot_index=ward["depot_index"],
        distance_unit="m",
        evaluator=ev_ward,
    )
    routes_a = g_ward.solve(customer_ids=ward["customer_ids"], max_vehicles=ward["fleet_k"])["routes"]
    r0 = routes_a[0]
    routes_b = [r0[:14] + [0], [0] + r0[14:], routes_a[1], routes_a[2]]

    eval_a = ev_ward.evaluate_solution(routes_a)
    eval_b = ev_ward.evaluate_solution(routes_b)
    assert eval_a["is_valid"] is True and eval_b["is_valid"] is True
    assert eval_a["active_vehicles"] == 3 and eval_b["active_vehicles"] == 4
    assert eval_b["total_co2_kg"] < eval_a["total_co2_kg"]
    assert eval_b["total_cost_vnd"] > eval_a["total_cost_vnd"]
    assert eval_b["fixed_cost_vnd"] - eval_a["fixed_cost_vnd"] == pytest.approx(FIXED_VEHICLE_COST_VND, abs=1e-6)


def test_T12_explicit_distance_unit_invalid_fitness_and_benchmark_mode():
    """
    T12:
    1. Kiểm tra quy đổi mét -> km chính xác hệ số 1.000 bằng tham số tường minh distance_unit='m'
       (không đoán bằng np.mean > 50).
    2. Từ chối distance_unit không hợp lệ.
    3. Nghiệm invalid qua RouteValidator phải trả is_valid=False và fitness=+inf (không cộng penalty hữu hạn).
    4. Chế độ benchmark_mode=True không tính Fuel/CO2/Cost.
    """
    mat_m = np.array([
        [0.0, 200.0, 300.0],
        [200.0, 0.0, 150.0],
        [300.0, 150.0, 0.0],
    ])
    demands = {0: 0.0, 1: 40.0, 2: 60.0}

    with pytest.raises(ValueError, match="distance_unit"):
        RouteEvaluator(distance_matrix=mat_m, demands=demands, capacity_q_max=100.0, distance_unit="mile")

    ev_m = RouteEvaluator(distance_matrix=mat_m, demands=demands, capacity_q_max=100.0, distance_unit="m", max_vehicles=2)
    ev_km = RouteEvaluator(distance_matrix=mat_m / 1000.0, demands=demands, capacity_q_max=100.0, distance_unit="km", max_vehicles=2)

    valid_routes = [[0, 1, 2, 0]]
    r_m = ev_m.evaluate_solution(valid_routes)
    r_km = ev_km.evaluate_solution(valid_routes)

    assert r_m["is_valid"] is True
    assert r_m["total_distance_km"] == pytest.approx(0.65, abs=1e-9)
    assert r_m["total_distance_km"] == pytest.approx(r_km["total_distance_km"], abs=1e-9)
    assert r_m["total_fuel_liters"] == pytest.approx(r_km["total_fuel_liters"], abs=1e-12)
    assert r_m["fixed_cost_vnd"] == pytest.approx(FIXED_VEHICLE_COST_VND, abs=1e-6)

    # Thêm xe hoạt động -> tăng fixed_cost
    r_two = ev_m.evaluate_solution([[0, 1, 0], [0, 2, 0]])
    assert r_two["active_vehicles"] == 2
    assert r_two["fixed_cost_vnd"] == pytest.approx(2.0 * FIXED_VEHICLE_COST_VND, abs=1e-6)

    # Nghiệm invalid (bỏ sót điểm 2) -> trả is_valid=False & fitness=+inf
    r_inv = ev_m.evaluate_solution([[0, 1, 0]])
    assert r_inv["is_valid"] is False
    assert r_inv["is_feasible"] is False
    assert np.isinf(r_inv["fitness"])
    assert len(r_inv["error_codes"]) > 0

    # Chế độ benchmark_mode=True: không tính nhiên liệu / CO2 / chi phí
    ev_bench = RouteEvaluator(distance_matrix=mat_m, demands=demands, capacity_q_max=100.0, benchmark_mode=True)
    r_bench = ev_bench.evaluate_solution(valid_routes)
    assert r_bench["fitness"] == pytest.approx(650.0, abs=1e-9)
    assert r_bench["total_fuel_liters"] == 0.0
    assert r_bench["total_co2_kg"] == 0.0
    assert r_bench["fixed_cost_vnd"] == 0.0

    # Kiểm tra tuyến standby [0, 0] không làm tăng active_vehicles hay fixed_cost_vnd
    r_with_standby = ev_m.evaluate_solution([[0, 1, 2, 0], [0, 0]])
    assert r_with_standby["is_valid"] is True
    assert r_with_standby["active_vehicles"] == 1
    assert r_with_standby["standby_vehicles"] == 1
    assert r_with_standby["fixed_cost_vnd"] == pytest.approx(FIXED_VEHICLE_COST_VND, abs=1e-6)

    # Kiểm tra customer_ids không liên tục trong dict demands (ví dụ ID 2, 4)
    sparse_mat = np.zeros((6, 6), dtype=float)
    for u in range(6):
        for v in range(6):
            if u != v:
                sparse_mat[u, v] = 250.0
    ev_sparse = RouteEvaluator(
        distance_matrix=sparse_mat,
        demands={0: 0.0, 2: 35.0, 4: 45.0},
        capacity_q_max=100.0,
        distance_unit="m",
        max_vehicles=2,
    )
    r_sparse = ev_sparse.evaluate_solution([[0, 2, 4, 0]])
    assert r_sparse["is_valid"] is True
    assert r_sparse["total_distance_km"] == pytest.approx(0.75, abs=1e-9)

    # Kiểm tra F_ward chuẩn hóa trên nghiệm cơ sở Greedy Tây Thạnh khớp đúng 1.000000
    ward = DataLoader().load_case_study()
    ev_ward = RouteEvaluator(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        depot_index=ward["depot_index"],
        max_vehicles=ward["fleet_k"],
        distance_unit="m",
        benchmark_mode=False,
        c_ref=WARD_REF_COST_VND,
        e_ref=WARD_REF_EMISSION_KG_CO2,
        lambda_weight=DEFAULT_LAMBDA_WEIGHT,
    )
    g_ward = GreedyNearestNeighbor(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        max_vehicles=ward["fleet_k"],
        depot_index=ward["depot_index"],
        distance_unit="m",
        evaluator=ev_ward,
    )
    res_g = g_ward.solve(customer_ids=ward["customer_ids"], max_vehicles=ward["fleet_k"])
    assert res_g["is_valid"] is True
    assert res_g["fitness"] == pytest.approx(1.0, abs=1e-6)
    assert res_g["total_cost_vnd"] == pytest.approx(WARD_REF_COST_VND, abs=1e-2)
    assert res_g["total_co2_kg"] == pytest.approx(WARD_REF_EMISSION_KG_CO2, abs=1e-6)

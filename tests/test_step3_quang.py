"""
Bộ Kiểm thử Step 3 — Nhiệm vụ 2 (Vũ Thế Quang): T08, T09, T14, T15 & Data Contract
Đề tài: SFO-VND Green Waste Routing

Bao phủ kiểm thử độc lập (không lấy file JSON tự xuất làm đáp án duy nhất):
- Kiểm tra hợp đồng đơn vị của DataLoader (distance_unit='m', không đoán bằng np.mean > 50, load_toy_instance).
- T08: Ma trận bất đối xứng d(i, j) != d(j, i) — xác nhận tính đúng chiều có hướng trên cả Toy giả lập và Tây Thạnh.
- T09: Ma trận chứa Inf / NaN / âm / đường chéo != 0 — báo lỗi rõ ràng, cấm fallback Haversine hoặc gán 0.
- T14: Greedy Nearest Neighbor trên Toy Instance, Phường Tây Thạnh, tie-break tất định và trả INFEASIBLE khi vượt K.
- T15: Tính tất định / tái lập — chạy 2 lần độc lập cùng đầu vào cho Decoder, Evaluator, Greedy khớp 100%.
"""

import os
import sys
import inspect
import pytest
import numpy as np
import pandas as pd

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.core.data_loader import DataLoader
from src.core.greedy_baseline import GreedyNearestNeighbor
from src.core.decoder import RouteDecoder
from src.core.evaluator import RouteEvaluator
from src.core.validator import RouteValidator


# =============================================================================
# 0. KIỂM TRA HỢP ĐỒNG ĐƠN VỊ DATA LOADER & LOAD_TOY_INSTANCE (BƯỚC 0.1 - 0.2)
# =============================================================================

def test_step3_dataloader_explicit_meter_unit_no_mean_guessing(tmp_path):
    """
    Xác nhận DataLoader giữ đúng đơn vị mét gốc ('m') kể cả khi trung bình ma trận <= 50.0
    (đã xóa bỏ hoàn toàn nhánh đoán đơn vị np.mean > 50.0).
    """
    loader = DataLoader(depot_index=0)

    # Tạo bộ dữ liệu nhỏ có khoảng cách mét nhỏ (12m, 18m -> mean < 50)
    pts_df = pd.DataFrame(
        {
            "point_id": [0, 1, 2],
            "latitude": [10.8122, 10.8123, 10.8124],
            "longitude": [106.6215, 106.6216, 106.6217],
            "demand_kg": [0.0, 40.0, 55.0],
        }
    )
    mat_m = np.array(
        [
            [0.0, 12.0, 25.0],
            [18.0, 0.0, 14.0],
            [30.0, 16.0, 0.0],
        ]
    )
    pts_csv = tmp_path / "pts.csv"
    mat_csv = tmp_path / "mat.csv"
    pts_df.to_csv(pts_csv, index=False)
    np.savetxt(mat_csv, mat_m, delimiter=",", fmt="%.1f")

    loaded = loader.load_case_study(str(pts_csv), str(mat_csv), distance_unit="m")
    assert loaded["distance_unit"] == "m"
    np.testing.assert_allclose(loaded["distance_matrix"], mat_m)
    np.testing.assert_allclose(loaded["distance_matrix_km"], mat_m / 1000.0)

    # Kiểm tra load_toy_instance()
    toy = loader.load_toy_instance()
    assert toy["dimension"] == 12
    assert toy["num_points"] == 13
    assert toy["fleet_k"] == 3
    assert toy["capacity_q_max"] == 200.0
    assert toy["distance_unit"] == "m"
    assert sum(toy["demands"].values()) == 420.0


# =============================================================================
# T08: MA TRẬN BẤT ĐỐI XỨNG — d(i, j) ĐƯỢC DÙNG ĐÚNG CHIỀU CÓ HƯỚNG
# =============================================================================

def test_T08_asymmetric_directed_matrix_exact_direction():
    """
    T08: Kiểm tra ma trận có hướng d(i, j) != d(j, i):
    - Phép tính tay trên ma trận bất đối xứng 4 nút:
      + Tuyến thuận 0 -> 1 -> 2 -> 0: d(0,1)=10 + d(1,2)=15 + d(2,0)=12 = 37.0 m
      + Tuyến ngược 0 -> 2 -> 1 -> 0: d(0,2)=35 + d(2,1)=80 + d(1,0)=50 = 165.0 m
    - Greedy xuất phát từ 0 phải chọn nút 1 (vì d(0,1)=10 < d(0,2)=35 dù chiều về d(1,0)=50 > d(2,0)=12).
    - Kiểm tra thêm trên ma trận thực tế 51x51 của Phường Tây Thạnh: d(0,1)=1487.6 != d(1,0)=1360.5.
    """
    asym_matrix = np.array(
        [
            [0.0, 10.0, 35.0, 60.0],
            [50.0, 0.0, 15.0, 40.0],
            [12.0, 80.0, 0.0, 20.0],
            [18.0, 25.0, 90.0, 0.0],
        ]
    )
    demands = {0: 0.0, 1: 40.0, 2: 50.0, 3: 30.0}

    greedy = GreedyNearestNeighbor(
        distance_matrix=asym_matrix,
        demands=demands,
        capacity_q_max=200.0,
        max_vehicles=1,
        depot_index=0,
        distance_unit="m",
    )

    # 1. Kiểm tra trace từng cạnh tính đúng chiều d[u, v] chứ không lấy d[v, u]
    trace_fwd = greedy.build_per_edge_trace([[0, 1, 2, 0]])
    trace_rev = greedy.build_per_edge_trace([[0, 2, 1, 0]])
    assert trace_fwd[0]["route_distance"] == pytest.approx(37.0, abs=1e-6)
    assert trace_rev[0]["route_distance"] == pytest.approx(165.0, abs=1e-6)
    assert trace_fwd[0]["edges"][0]["is_asymmetric"] is True

    # 2. Kiểm tra Greedy chọn đúng chiều đi nhỏ nhất: 0 -> 1 (10) -> 2 (15) -> 3 (20) -> 0 (18) = 63.0 m
    res = greedy.solve(customer_ids=[1, 2, 3], max_vehicles=1)
    assert res["status"] == "FEASIBLE"
    assert res["routes"] == [[0, 1, 2, 3, 0]]
    assert res["total_distance"] == pytest.approx(10.0 + 15.0 + 20.0 + 18.0, abs=1e-6)

    # 3. Kiểm tra trên ma trận thực tế Phường Tây Thạnh
    ward = DataLoader().load_case_study()
    mat_ward = ward["distance_matrix"]
    assert mat_ward[0, 1] == pytest.approx(1487.6, abs=1e-6)
    assert mat_ward[1, 0] == pytest.approx(1360.5, abs=1e-6)
    assert mat_ward[0, 1] != mat_ward[1, 0]


# =============================================================================
# T09: KHÔNG KẾT NỐI (INF) / NAN / ÂM / ĐƯỜNG CHÉO SAI — CẤM FALLBACK HAVERSINE/0
# =============================================================================

def test_T09_unreachable_or_nan_matrix_raises_without_fallback():
    """
    T09: Ma trận chứa Inf, NaN, giá trị âm hoặc đường chéo != 0 phải bị chặn nghiêm ngặt
    ở DataLoader, GreedyNearestNeighbor và RouteValidator (nếu hỗ trợ distance_matrix),
    tuyệt đối không tự gán 0 và không fallback sang Haversine.
    """
    loader = DataLoader(depot_index=0)
    pts_df = pd.DataFrame(
        {
            "point_id": [0, 1, 2],
            "latitude": [10.8122, 10.8130, 10.8140],
            "longitude": [106.6215, 106.6220, 106.6230],
            "demand_kg": [0.0, 50.0, 60.0],
        }
    )
    valid_mat = np.array(
        [
            [0.0, 300.0, 500.0],
            [320.0, 0.0, 250.0],
            [510.0, 260.0, 0.0],
        ]
    )
    demands = {0: 0.0, 1: 50.0, 2: 60.0}

    # 1. Cạnh vô cực (Inf) trong DataLoader -> ValueError
    inf_mat = valid_mat.copy()
    inf_mat[2, 0] = np.inf
    with pytest.raises(ValueError, match="UNREACHABLE_EDGE|NaN/Inf"):
        loader.preprocess_case_study_data(pts_df, inf_mat, capacity_q_max=1500.0)

    # 2. Cạnh vô cực (Inf) trong GreedyNearestNeighbor -> trả INFEASIBLE với mã UNREACHABLE_EDGE (không gán 0)
    greedy_inf = GreedyNearestNeighbor(
        distance_matrix=inf_mat,
        demands=demands,
        capacity_q_max=1500.0,
        max_vehicles=2,
        depot_index=0,
    )
    res_inf = greedy_inf.solve(customer_ids=[1, 2], max_vehicles=2)
    assert res_inf["status"] == "INFEASIBLE"
    assert res_inf["is_valid"] is False
    assert "UNREACHABLE_EDGE" in res_inf["error_codes"]
    assert np.isinf(res_inf["fitness"])

    # 3. Giá trị NaN trong ma trận -> ValueError ngay lập tức ở cả DataLoader và Greedy
    nan_mat = valid_mat.copy()
    nan_mat[0, 1] = np.nan
    with pytest.raises(ValueError):
        loader.preprocess_case_study_data(pts_df, nan_mat, capacity_q_max=1500.0)
    greedy_nan = GreedyNearestNeighbor(distance_matrix=nan_mat, demands=demands, capacity_q_max=1500.0)
    with pytest.raises(ValueError, match="NAN_DISTANCE|NaN"):
        greedy_nan.solve(customer_ids=[1, 2])

    # 4. Khoảng cách âm & Đường chéo != 0 -> ValueError (không tự sửa ngầm đường chéo về 0)
    neg_mat = valid_mat.copy()
    neg_mat[1, 2] = -10.0
    with pytest.raises(ValueError):
        loader.preprocess_case_study_data(pts_df, neg_mat, capacity_q_max=1500.0)

    bad_diag_mat = valid_mat.copy()
    bad_diag_mat[1, 1] = 5.0
    with pytest.raises(ValueError, match="Đường chéo|INVALID_DIAGONAL"):
        loader.preprocess_case_study_data(pts_df, bad_diag_mat, capacity_q_max=1500.0)

    # 5. Nếu RouteValidator của Nhiệm vụ 3 đã nhận tham số distance_matrix, xác nhận Validator cũng bắt UNREACHABLE_EDGE
    validator = RouteValidator(capacity_q_max=1500.0, depot_index=0)
    sig = inspect.signature(validator.validate_solution)
    if "distance_matrix" in sig.parameters:
        v_res = validator.validate_solution(
            routes=[[0, 1, 2, 0]],
            demands=demands,
            total_customers=2,
            capacity_q_max=1500.0,
            max_vehicles=2,
            distance_matrix=inf_mat,
        )
        is_ok = v_res["is_valid"] if isinstance(v_res, dict) else v_res[0]
        assert is_ok is False


# =============================================================================
# T14: GREEDY TRÊN TOY & PHƯỜNG TÂY THẠNH + TIE-BREAK + BẤT KHẢ THI KHI VƯỢT K
# =============================================================================

def test_T14_greedy_valid_on_toy_and_ward_and_infeasible_when_fleet_exceeded():
    """
    T14: Kiểm tra toàn diện Greedy Nearest Neighbor:
    1. Trên Toy Instance (K=3, Q=200): trả FEASIBLE hợp lệ, đủ 12 điểm, K_active <= 3, khớp tổng ma trận độc lập.
    2. Trên Phường Tây Thạnh (K=4, Q=1500): trả FEASIBLE hợp lệ, đủ 50 điểm, tổng tải = 3345 kg, trace >= 6 bước.
    3. Khi siết K nhỏ không đủ chứa tổng rác (K=2): trả INFEASIBLE có lý do, không xóa điểm, không tự tăng xe.
    4. Khi hai ứng viên bằng khoảng cách: tie-break tất định chọn point_id nhỏ hơn.
    """
    loader = DataLoader()

    # 1. Toy Instance (K=3, Q=200)
    toy = loader.load_toy_instance()
    g_toy = GreedyNearestNeighbor(
        distance_matrix=toy["distance_matrix"],
        demands=toy["demands"],
        capacity_q_max=toy["capacity_q_max"],
        max_vehicles=toy["fleet_k"],
        depot_index=toy["depot_index"],
        distance_unit="m",
    )
    res_toy = g_toy.solve(customer_ids=toy["customer_ids"], max_vehicles=toy["fleet_k"])
    assert res_toy["status"] == "FEASIBLE"
    assert res_toy["is_valid"] is True
    assert res_toy["active_vehicle_count"] <= 3
    assert res_toy["total_load_kg"] == pytest.approx(420.0, abs=1e-6)
    assert len(res_toy["decision_trace"]) >= 6

    # Tính độc lập tổng khoảng cách các tuyến Toy từ ma trận gốc
    expected_toy_dist = sum(
        toy["distance_matrix"][r[i], r[i + 1]]
        for r in res_toy["routes"]
        for i in range(len(r) - 1)
    )
    assert res_toy["total_distance"] == pytest.approx(expected_toy_dist, abs=1e-6)

    # 2. Phường Tây Thạnh (K=4, Q=1500)
    ward = loader.load_case_study()
    g_ward = GreedyNearestNeighbor(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        max_vehicles=ward["fleet_k"],
        depot_index=ward["depot_index"],
        distance_unit="m",
    )
    res_ward = g_ward.solve(customer_ids=ward["customer_ids"], max_vehicles=ward["fleet_k"])
    assert res_ward["status"] == "FEASIBLE"
    assert res_ward["is_valid"] is True
    assert res_ward["active_vehicle_count"] <= 4
    assert res_ward["total_load_kg"] == pytest.approx(3345.0, abs=1e-6)
    assert len(res_ward["decision_trace"]) >= 6

    visited_ward = [pt for r in res_ward["routes"] for pt in r if pt != 0]
    assert len(visited_ward) == 50
    assert sorted(visited_ward) == list(range(1, 51))

    expected_ward_dist = sum(
        ward["distance_matrix"][r[i], r[i + 1]]
        for r in res_ward["routes"]
        for i in range(len(r) - 1)
    )
    assert res_ward["total_distance"] == pytest.approx(expected_ward_dist, abs=1e-6)
    assert res_ward["total_distance_km"] == pytest.approx(expected_ward_dist / 1000.0, abs=1e-6)

    # 3. Ép K=2 trên Tây Thạnh (2 * 1500 = 3000 < 3345 kg) -> bắt buộc trả INFEASIBLE, không mở xe thứ 3
    res_infeas = g_ward.solve(customer_ids=ward["customer_ids"], max_vehicles=2)
    assert res_infeas["status"] == "INFEASIBLE"
    assert res_infeas["is_valid"] is False
    assert len(res_infeas["routes"]) == 2
    assert len(res_infeas["unserved_customers"]) > 0
    served_in_two = [pt for r in res_infeas["routes"] for pt in r if pt != 0]
    assert sorted(served_in_two + res_infeas["unserved_customers"]) == list(range(1, 51))

    # 4. Kiểm tra tie-break tất định: d(0->1) == d(0->2) == 20.0 -> phải chọn ID 1 trước ID 2
    tie_mat = np.array(
        [
            [0.0, 20.0, 20.0],
            [20.0, 0.0, 10.0],
            [20.0, 10.0, 0.0],
        ]
    )
    g_tie = GreedyNearestNeighbor(
        distance_matrix=tie_mat,
        demands={0: 0.0, 1: 30.0, 2: 30.0},
        capacity_q_max=100.0,
        max_vehicles=1,
    )
    res_tie = g_tie.solve(customer_ids=[1, 2], max_vehicles=1)
    assert res_tie["routes"] == [[0, 1, 2, 0]]
    assert res_tie["decision_trace"][0]["chosen_node"] == 1
    assert res_tie["decision_trace"][0]["tie_break_used"] is True


# =============================================================================
# T15: HAI LẦN CHẠY CÙNG ĐẦU VÀO — KẾT QUẢ XÁC ĐỊNH 100% & LOG TRUY VẾT ĐƯỢC
# =============================================================================

def test_T15_deterministic_reproducibility_across_two_runs():
    """
    T15: Thực thi 2 lần hoàn toàn độc lập với cùng dữ liệu đầu vào cho
    RouteDecoder, RouteEvaluator và GreedyNearestNeighbor -> đầu ra và trace khớp tuyệt đối 100%.
    """
    loader1 = DataLoader()
    loader2 = DataLoader()

    ward1 = loader1.load_case_study()
    ward2 = loader2.load_case_study()

    # 1. Greedy chạy 2 lần độc lập trên Phường Tây Thạnh
    g1 = GreedyNearestNeighbor(
        distance_matrix=ward1["distance_matrix"],
        demands=ward1["demands"],
        capacity_q_max=ward1["capacity_q_max"],
        max_vehicles=ward1["fleet_k"],
        distance_unit="m",
    )
    g2 = GreedyNearestNeighbor(
        distance_matrix=ward2["distance_matrix"],
        demands=ward2["demands"],
        capacity_q_max=ward2["capacity_q_max"],
        max_vehicles=ward2["fleet_k"],
        distance_unit="m",
    )
    r1 = g1.solve(customer_ids=ward1["customer_ids"])
    r2 = g2.solve(customer_ids=ward2["customer_ids"])

    assert r1["routes"] == r2["routes"]
    assert r1["total_distance"] == r2["total_distance"]
    assert r1["total_load_kg"] == r2["total_load_kg"]
    assert r1["decision_trace"] == r2["decision_trace"]
    assert r1["per_edge_trace"] == r2["per_edge_trace"]

    # 2. Decoder + Evaluator chạy 2 lần cùng một vector Random-Key cố định
    rng = np.random.default_rng(42)
    fixed_vec = rng.random(ward1["dimension"])

    dec1 = RouteDecoder(capacity_q_max=ward1["capacity_q_max"], depot_index=0)
    dec2 = RouteDecoder(capacity_q_max=ward2["capacity_q_max"], depot_index=0)
    routes_d1 = dec1.decode(fixed_vec.copy(), ward1["demands"], capacity_q_max=ward1["capacity_q_max"])
    routes_d2 = dec2.decode(fixed_vec.copy(), ward2["demands"], capacity_q_max=ward2["capacity_q_max"])
    assert routes_d1 == routes_d2

    # Kiểm tra cả chế độ optimal 2D Split DP với ma trận khoảng cách có hướng và giới hạn K=4
    dp1 = dec1.decode(
        fixed_vec.copy(),
        ward1["demands"],
        capacity_q_max=ward1["capacity_q_max"],
        distance_matrix=ward1["distance_matrix"],
        split_mode="optimal",
        customer_ids=ward1["customer_ids"],
        max_vehicles=ward1["fleet_k"],
        return_detail=True,
    )
    dp2 = dec2.decode(
        fixed_vec.copy(),
        ward2["demands"],
        capacity_q_max=ward2["capacity_q_max"],
        distance_matrix=ward2["distance_matrix"],
        split_mode="optimal",
        customer_ids=ward2["customer_ids"],
        max_vehicles=ward2["fleet_k"],
        return_detail=True,
    )
    assert dp1 == dp2

    ev1 = RouteEvaluator(
        distance_matrix=ward1["distance_matrix"],
        demands=ward1["demands"],
        capacity_q_max=ward1["capacity_q_max"],
        max_vehicles=ward1["fleet_k"],
        distance_unit="m",
    )
    ev2 = RouteEvaluator(
        distance_matrix=ward2["distance_matrix"],
        demands=ward2["demands"],
        capacity_q_max=ward2["capacity_q_max"],
        max_vehicles=ward2["fleet_k"],
        distance_unit="m",
    )
    eval_out1 = ev1.evaluate_solution(routes_d1)
    eval_out2 = ev2.evaluate_solution(routes_d2)
    assert eval_out1["fitness"] == eval_out2["fitness"]
    assert eval_out1["total_distance_km"] == eval_out2["total_distance_km"]
    assert eval_out1["total_co2_kg"] == eval_out2["total_co2_kg"]

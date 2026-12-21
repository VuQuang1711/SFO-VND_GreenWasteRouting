"""
Bộ Kiểm thử Step 3 — Nhiệm vụ 3 (Nguyễn Ngọc Thảo Hiền): T01–T07, T10, T13
Đề tài: SFO-VND Green Waste Routing

Nguyên tắc thiết kế kiểm thử (Công việc 3.7 & 3.10):
- Mọi giá trị kỳ vọng (Expected) đều được tính toán độc lập bằng tay trước khi gọi hàm,
  tuyệt đối không lấy output tự sinh từ JSON hay từ chính hàm đang test làm đáp án.
- Bao phủ đầy đủ 9 mã kiểm thử của Nhiệm vụ 3:
  + T01: Random-Key vector hợp lệ (cả ID mặc định 1..n và customer_ids không liên tục + chặn lỗi cấu hình ID).
  + T02: Random-Key có giá trị khóa trùng nhau (tie-break tất định ưu tiên point_id nhỏ hơn, tái lập 100%).
  + T03: Random-Key chứa NaN / +Inf / -Inf (từ chối bằng ValueError, không âm thầm sắp xếp).
  + T04: Greedy Split & Split DP 2 chiều trên Toy Instance (từng tuyến <= Q, số xe <= K, hỗ trợ route_cost_fn).
  + T05: Không tồn tại cách chia tuyến với giới hạn K hiện tại (trả INFEASIBLE, giữ nguyên dữ liệu demands gốc).
  + T06: Thiếu khách / trùng khách / ID khách lạ (Validator bắt đúng mã lỗi và chỉ rõ danh sách ID cụ thể).
  + T07: Tuyến sai Depot đầu-cuối / có Depot 0 nằm giữa tuyến / số xe active > K / ma trận có hướng bất đối xứng.
  + T10: Tuyến xe dự phòng rỗng [0, 0] được tách vào standby_vehicles, không tính vào active_vehicles.
  + T13: Đối chứng nghiệm chuẩn CVRPLIB (.vrp + .sol) qua RouteValidator mới và RouteEvaluator(benchmark_mode=True)
         khớp tuyệt đối 100% với BKS công bố.
"""

import os
import sys
import copy
import json
import pytest
import numpy as np

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.core.data_loader import DataLoader
from src.core.cvrplib_loader import CVRPLIBLoader
from src.core.decoder import (
    RouteDecoder,
    ERROR_RANDOM_KEY_NON_FINITE,
    ERROR_CUSTOMER_IDS_LENGTH_MISMATCH,
    ERROR_DEPOT_IN_CUSTOMER_IDS,
    ERROR_DUPLICATE_CUSTOMER_IDS,
)
from src.core.validator import (
    RouteValidator,
    ERROR_CUSTOMER_MISSING,
    ERROR_CUSTOMER_DUPLICATE,
    ERROR_UNKNOWN_CUSTOMER_ID,
    ERROR_INVALID_DEPOT_TERMINAL,
    ERROR_INTERIOR_DEPOT_VISIT,
    ERROR_NEGATIVE_OR_NAN_DEMAND,
    ERROR_DEMAND_EXCEEDS_CAPACITY,
    ERROR_OVER_CAPACITY,
    ERROR_FLEET_SIZE_EXCEEDED,
    ERROR_UNREACHABLE_EDGE,
)
from src.core.evaluator import RouteEvaluator

# Hằng số cấu hình các ca kiểm thử tính tay độc lập (tránh dùng magic numbers rải rác)
DEPOT_ID: int = 0
TOY_CAPACITY_KG: float = 200.0
TOY_FLEET_K: int = 3
TOY_TOTAL_DEMAND_KG: float = 420.0
TOY_GREEDY_SPLIT_NATURAL_TOUR_DIST_M: float = 390.72
TOY_OPTIMAL_SPLIT_NATURAL_TOUR_DIST_M: float = 309.36
TOY_SHUFFLED_TOUR = [2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11]
TOY_GREEDY_SPLIT_SHUFFLED_TOUR_DIST_M: float = 465.31
TOY_OPTIMAL_SPLIT_SHUFFLED_TOUR_DIST_M: float = 390.52
INFEASIBLE_TOY_FLEET_K: int = 2
REPEAT_DETERMINISM_RUNS: int = 5

REPRESENTATIVE_CVRPLIB_CASES = [
    ("E-n33-k4", 4, 835),
    ("B-n50-k7", 7, 741),
    ("E-n51-k5", 5, 521),
]


# =============================================================================
# T01: RANDOM-KEY VECTOR HỢP LỆ & MAPPING CUSTOMER_IDS TƯỜNG MINH
# =============================================================================

def test_T01_random_key_valid_mapping_and_customer_id_guards():
    """
    T01: Kiểm tra ánh xạ Random-Key hợp lệ và bảo vệ đầu vào customer_ids:
    - Tính tay trên 6 khách hàng ID không liên tục [10, 12, 25, 30, 41, 50]
      với vector khóa phân biệt [0.60, 0.22, 0.85, 0.10, 0.35, 0.40]:
      0.10 (ID 30) < 0.22 (ID 12) < 0.35 (ID 41) < 0.40 (ID 50) < 0.60 (ID 10) < 0.85 (ID 25)
      => Giant Tour kỳ vọng: [30, 12, 41, 50, 10, 25].
    - Kiểm tra chặn nghiêm ngặt: lệch độ dài customer_ids, chứa Depot 0, hoặc trùng ID.
    """
    decoder = RouteDecoder(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)

    custom_ids = [10, 12, 25, 30, 41, 50]
    keys = [0.60, 0.22, 0.85, 0.10, 0.35, 0.40]
    expected_tour = [30, 12, 41, 50, 10, 25]

    actual_tour = decoder.random_key_to_tour(keys, customer_ids=custom_ids)
    assert actual_tour.tolist() == expected_tour
    assert DEPOT_ID not in actual_tour.tolist()
    assert len(set(actual_tour.tolist())) == len(custom_ids)

    # Kiểm tra mặc định 1..N khi không truyền customer_ids
    default_tour = decoder.random_key_to_tour([0.40, 0.10, 0.30, 0.20])
    assert default_tour.tolist() == [2, 4, 3, 1]

    # Chặn lỗi len(vector) != len(customer_ids)
    with pytest.raises(ValueError, match=ERROR_CUSTOMER_IDS_LENGTH_MISMATCH):
        decoder.random_key_to_tour([0.1, 0.2, 0.3], customer_ids=[10, 20])

    # Chặn lỗi customer_ids chứa Depot 0
    with pytest.raises(ValueError, match=ERROR_DEPOT_IN_CUSTOMER_IDS):
        decoder.random_key_to_tour([0.1, 0.2, 0.3], customer_ids=[1, DEPOT_ID, 3])

    # Chặn lỗi customer_ids bị trùng lặp ID
    with pytest.raises(ValueError, match=ERROR_DUPLICATE_CUSTOMER_IDS):
        decoder.random_key_to_tour([0.1, 0.2, 0.3], customer_ids=[5, 8, 5])


# =============================================================================
# T02: RANDOM-KEY CÓ KHÓA TRÙNG NHAU — TIE-BREAK TẤT ĐỊNH & TÁI LẬP
# =============================================================================

def test_T02_random_key_ties_deterministic_reproducible():
    """
    T02: Kiểm tra quy tắc xử lý khóa bằng nhau (tie-break ưu tiên point_id nhỏ hơn):
    - Đầu vào cố tình truyền customer_ids không theo thứ tự tăng dần: [10, 41, 25, 30, 12, 50]
      kèm vector khóa có cặp trùng 0.25 tại ID=41 và ID=12: [0.60, 0.25, 0.85, 0.10, 0.25, 0.40].
    - Tính tay độc lập:
      + 0.10 -> ID 30
      + 0.25 (trùng giữa ID 41 và ID 12) -> ưu tiên 12 < 41 => 12 đứng trước 41
      + 0.40 -> ID 50
      + 0.60 -> ID 10
      + 0.85 -> ID 25
      => Kết quả duy nhất: [30, 12, 41, 50, 10, 25].
    """
    decoder = RouteDecoder(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)

    unsorted_ids = [10, 41, 25, 30, 12, 50]
    tied_vector = [0.60, 0.25, 0.85, 0.10, 0.25, 0.40]
    expected_tour = [30, 12, 41, 50, 10, 25]

    for _ in range(REPEAT_DETERMINISM_RUNS):
        tour = decoder.random_key_to_tour(tied_vector, customer_ids=unsorted_ids)
        assert tour.tolist() == expected_tour

    # Trường hợp tất cả khóa bằng nhau tuyệt đối -> luôn trả thứ tự ID tăng dần
    all_equal_tour = decoder.random_key_to_tour([0.5, 0.5, 0.5, 0.5], customer_ids=[9, 3, 7, 1])
    assert all_equal_tour.tolist() == [1, 3, 7, 9]


# =============================================================================
# T03: RANDOM-KEY CHỨA NAN / INF — TỪ CHỐI NGAY LẬP TỨC
# =============================================================================

@pytest.mark.parametrize(
    "invalid_vector",
    [
        [0.15, float("nan"), 0.45, 0.80],
        [float("inf"), 0.20, 0.50],
        [0.10, 0.30, float("-inf")],
    ],
)
def test_T03_random_key_nan_or_inf_rejected(invalid_vector):
    """
    T03: Mọi vector Random-Key chứa NaN, +Inf hoặc -Inf đều phải bị từ chối bằng ValueError,
    tuyệt đối không âm thầm đẩy NaN về cuối mảng và trả hoán vị giả.
    """
    decoder = RouteDecoder(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)
    with pytest.raises(ValueError, match=ERROR_RANDOM_KEY_NON_FINITE):
        decoder.random_key_to_tour(invalid_vector)


# =============================================================================
# T04: SPLIT PHÂN TUYẾN TRÊN TOY & SO SÁNH GREEDY SPLIT VS SPLIT DP 2 CHIỀU
# =============================================================================

def test_T04_split_toy_instance_greedy_vs_2d_dp_and_fleet_limit():
    """
    T04: Kiểm tra bộ chia tuyến trên Toy Instance (K=3, Q=200 kg) và đồ thị giới hạn đội xe:
    1. Trên Giant Tour [1..12] của Toy Instance:
       - Greedy Split cắt tham lam: [0,1,2,3,4,5,0] (175 kg), [0,6,7,8,9,10,0] (170 kg), [0,11,12,0] (75 kg)
         => tổng khoảng cách tính tay = 390.72 m (3 xe <= K=3, hợp lệ).
       - Split DP 2 chiều (K=3) cắt đúng ranh giới 3 cụm: [0,1,2,3,4,0] (140 kg), [0,5,6,7,8,0] (135 kg),
         [0,9,10,11,12,0] (145 kg) => tổng khoảng cách = 309.36 m (rút ngắn 81.36 m so với Greedy Split).
       - Hoán vị xáo trộn cặp điểm [2,1,4,3,6,5,8,7,10,9,12,11]: Greedy Split = 465.31 m vs Split DP 2D = 390.52 m (rút ngắn 74.79 m).
    2. Trên đồ thị 4 điểm có K=3, Q=100 kg, q_i=40 kg (d(0,i)=d(i,0)=10; d(1,2)=40; d(2,3)=25; d(3,4)=40):
       - Split 1 chiều không giới hạn xe chọn 4 xe lẻ (cost=80.0, nhưng 4 xe > K=3 -> bị Validator bác bỏ).
       - Greedy Split (K=3) chọn [0,1,2,0] + [0,3,4,0] (2 xe <= 3, cost=120.0).
       - Split DP 2 chiều (K=3) chọn [0,1,0] + [0,2,3,0] + [0,4,0] (3 xe <= 3, cost=85.0, hợp lệ và tối ưu).
    3. Kiểm tra truyền callback route_cost_fn (hàm chi phí tùy chỉnh có tải trọng tích lũy).
    """
    toy = DataLoader().load_toy_instance()
    decoder = RouteDecoder(capacity_q_max=toy["capacity_q_max"], depot_index=toy["depot_index"])
    validator = RouteValidator(capacity_q_max=toy["capacity_q_max"], depot_index=toy["depot_index"])
    mat_toy = toy["distance_matrix"]
    demands_toy = toy["demands"]

    natural_tour = list(range(1, 13))

    # 1a. Greedy Split trên Toy
    gs_res = decoder.greedy_split(
        natural_tour,
        demands_toy,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert gs_res["status"] == "FEASIBLE"
    assert gs_res["routes"] == [
        [0, 1, 2, 3, 4, 5, 0],
        [0, 6, 7, 8, 9, 10, 0],
        [0, 11, 12, 0],
    ]
    assert gs_res["route_loads"] == [175.0, 170.0, 75.0]
    gs_dist = sum(mat_toy[r[i], r[i + 1]] for r in gs_res["routes"] for i in range(len(r) - 1))
    assert gs_dist == pytest.approx(TOY_GREEDY_SPLIT_NATURAL_TOUR_DIST_M, abs=1e-6)

    val_gs = validator.validate_detailed(
        routes=gs_res["routes"],
        demands=demands_toy,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        distance_matrix=mat_toy,
    )
    assert val_gs["is_valid"] is True

    # 1b. Split DP 2 chiều (K=3) trên cùng Giant Tour [1..12]
    dp_res = decoder.optimal_split_dp(
        natural_tour,
        demands_toy,
        distance_matrix=mat_toy,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert dp_res["status"] == "FEASIBLE"
    assert dp_res["routes"] == [
        [0, 1, 2, 3, 4, 0],
        [0, 5, 6, 7, 8, 0],
        [0, 9, 10, 11, 12, 0],
    ]
    assert dp_res["route_loads"] == [140.0, 135.0, 145.0]
    assert dp_res["total_cost"] == pytest.approx(TOY_OPTIMAL_SPLIT_NATURAL_TOUR_DIST_M, abs=1e-6)
    assert dp_res["total_cost"] < gs_dist

    val_dp = validator.validate_detailed(
        routes=dp_res["routes"],
        demands=demands_toy,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        distance_matrix=mat_toy,
    )
    assert val_dp["is_valid"] is True

    # 1c. Hoán vị Toy #2 (xáo trộn cặp điểm lân cận: [2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11])
    gs_shuf = decoder.greedy_split(
        TOY_SHUFFLED_TOUR,
        demands_toy,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert gs_shuf["status"] == "FEASIBLE"
    assert gs_shuf["routes"] == [
        [0, 2, 1, 4, 3, 6, 0],
        [0, 5, 8, 7, 10, 9, 12, 0],
        [0, 11, 0],
    ]
    assert gs_shuf["route_loads"] == [190.0, 190.0, 40.0]
    gs_shuf_dist = sum(
        mat_toy[r[i], r[i + 1]] for r in gs_shuf["routes"] for i in range(len(r) - 1)
    )
    assert gs_shuf_dist == pytest.approx(TOY_GREEDY_SPLIT_SHUFFLED_TOUR_DIST_M, abs=1e-2)
    assert validator.validate_detailed(
        routes=gs_shuf["routes"],
        demands=demands_toy,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        distance_matrix=mat_toy,
    )["is_valid"] is True

    dp_shuf = decoder.optimal_split_dp(
        TOY_SHUFFLED_TOUR,
        demands_toy,
        distance_matrix=mat_toy,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert dp_shuf["status"] == "FEASIBLE"
    assert dp_shuf["routes"] == [
        [0, 2, 1, 4, 3, 0],
        [0, 6, 5, 8, 7, 0],
        [0, 10, 9, 12, 11, 0],
    ]
    assert dp_shuf["route_loads"] == [140.0, 135.0, 145.0]
    assert dp_shuf["total_cost"] == pytest.approx(TOY_OPTIMAL_SPLIT_SHUFFLED_TOUR_DIST_M, abs=1e-2)
    assert dp_shuf["total_cost"] < gs_shuf_dist
    assert validator.validate_detailed(
        routes=dp_shuf["routes"],
        demands=demands_toy,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        distance_matrix=mat_toy,
    )["is_valid"] is True

    # 2. Chứng minh vai trò đếm xe k <= K của Split DP 2 chiều so với Split 1 chiều không giới hạn xe
    mat_4 = np.array(
        [
            [0.0, 10.0, 10.0, 10.0, 10.0],
            [10.0, 0.0, 40.0, 50.0, 50.0],
            [10.0, 40.0, 0.0, 25.0, 50.0],
            [10.0, 50.0, 25.0, 0.0, 40.0],
            [10.0, 50.0, 50.0, 40.0, 0.0],
        ]
    )
    demands_4 = {0: 0.0, 1: 40.0, 2: 40.0, 3: 40.0, 4: 40.0}
    dec_4 = RouteDecoder(capacity_q_max=100.0, depot_index=0)
    val_4 = RouteValidator(capacity_q_max=100.0, depot_index=0)

    unconstrained_dp = dec_4.optimal_split_dp([1, 2, 3, 4], demands_4, distance_matrix=mat_4, max_vehicles=None)
    assert unconstrained_dp["active_vehicle_count"] == 4
    assert unconstrained_dp["total_cost"] == pytest.approx(80.0, abs=1e-6)
    assert val_4.validate_detailed(unconstrained_dp["routes"], demands_4, total_customers=4, max_vehicles=3)["is_valid"] is False

    fleet_limited_dp = dec_4.optimal_split_dp([1, 2, 3, 4], demands_4, distance_matrix=mat_4, max_vehicles=3)
    assert fleet_limited_dp["status"] == "FEASIBLE"
    assert fleet_limited_dp["routes"] == [[0, 1, 0], [0, 2, 3, 0], [0, 4, 0]]
    assert fleet_limited_dp["total_cost"] == pytest.approx(85.0, abs=1e-6)
    assert val_4.validate_detailed(fleet_limited_dp["routes"], demands_4, total_customers=4, max_vehicles=3)["is_valid"] is True

    # 3. Kiểm tra callback route_cost_fn (chi phí tuyến phụ thuộc tải tích lũy + chi phí mở xe)
    fixed_vehicle_fee = 500.0

    def custom_green_cost(route):
        dist_sum = sum(mat_toy[route[i], route[i + 1]] for i in range(len(route) - 1))
        return float(dist_sum + fixed_vehicle_fee)

    dp_cb = decoder.optimal_split_dp(
        natural_tour,
        demands_toy,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        route_cost_fn=custom_green_cost,
    )
    assert dp_cb["status"] == "FEASIBLE"
    assert dp_cb["total_cost"] == pytest.approx(
        TOY_OPTIMAL_SPLIT_NATURAL_TOUR_DIST_M + TOY_FLEET_K * fixed_vehicle_fee,
        abs=1e-6,
    )


# =============================================================================
# T05: KHÔNG TỒN TẠI CÁCH CẮT CHO K HIỆN TẠI — TRẢ INFEASIBLE, KHÔNG SỬA DỮ LIỆU
# =============================================================================

def test_T05_split_infeasible_when_fleet_insufficient_without_mutating_data():
    """
    T05: Trên Toy Instance (tổng rác = 420 kg, sức chứa Q = 200 kg/xe), nếu giới hạn K = 2 xe
    thì tổng sức chứa tối đa chỉ đạt 2 * 200 = 400 kg < 420 kg => không tồn tại bất kỳ cách cắt hợp lệ nào.
    - Cả Greedy Split và Split DP 2 chiều bắt buộc trả trạng thái INFEASIBLE + mã lỗi FLEET_SIZE_EXCEEDED.
    - Dữ liệu demands gốc phải được giữ nguyên 100%, tuyệt đối không bị cắt giảm để ép ra nghiệm.
    """
    toy = DataLoader().load_toy_instance()
    demands_original = copy.deepcopy(toy["demands"])
    tour = list(range(1, 13))
    decoder = RouteDecoder(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)

    gs_infeas = decoder.greedy_split(
        tour,
        toy["demands"],
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=INFEASIBLE_TOY_FLEET_K,
    )
    assert gs_infeas["status"] == "INFEASIBLE"
    assert gs_infeas["is_valid"] is False
    assert ERROR_FLEET_SIZE_EXCEEDED in gs_infeas["error_codes"]
    assert gs_infeas["routes"] == []

    dp_infeas = decoder.optimal_split_dp(
        tour,
        toy["demands"],
        distance_matrix=toy["distance_matrix"],
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=INFEASIBLE_TOY_FLEET_K,
    )
    assert dp_infeas["status"] == "INFEASIBLE"
    assert dp_infeas["is_valid"] is False
    assert ERROR_FLEET_SIZE_EXCEEDED in dp_infeas["error_codes"]
    assert np.isinf(dp_infeas["total_cost"])

    # Khi gọi chế độ danh sách mặc định return_detail=False thì phải ném ValueError tường minh
    with pytest.raises(ValueError, match="INFEASIBLE"):
        decoder.split_decoder(
            tour,
            toy["demands"],
            capacity_q_max=TOY_CAPACITY_KG,
            max_vehicles=INFEASIBLE_TOY_FLEET_K,
            return_detail=False,
        )
    with pytest.raises(ValueError, match="INFEASIBLE"):
        decoder.optimal_split_decoder(
            tour,
            toy["demands"],
            distance_matrix=toy["distance_matrix"],
            capacity_q_max=TOY_CAPACITY_KG,
            max_vehicles=INFEASIBLE_TOY_FLEET_K,
            return_detail=False,
        )

    # Xác nhận dữ liệu đầu vào không hề bị chỉnh sửa ngầm
    assert toy["demands"] == demands_original
    assert sum(toy["demands"].values()) == pytest.approx(TOY_TOTAL_DEMAND_KG, abs=1e-6)

    # Kiểm tra biên 1: đồ thị có điểm bị cô lập (inf) dù có max_vehicles phải trả UNREACHABLE_EDGE (không nhầm sang FLEET_SIZE_EXCEEDED)
    mat_disconnected = np.array(
        [
            [0.0, 10.0, float("inf")],
            [10.0, 0.0, float("inf")],
            [float("inf"), float("inf"), 0.0],
        ]
    )
    dec_small = RouteDecoder(capacity_q_max=100.0, depot_index=0)
    res_unreach = dec_small.optimal_split_dp(
        [1, 2], {0: 0.0, 1: 20.0, 2: 20.0}, distance_matrix=mat_disconnected, max_vehicles=3
    )
    assert res_unreach["status"] == "INFEASIBLE"
    assert res_unreach["error_codes"] == [ERROR_UNREACHABLE_EDGE]

    # Kiểm tra biên 2: decode(split_mode="optimal") thiếu distance_matrix và route_cost_fn phải ném ValueError (không âm thầm rơi về Greedy)
    with pytest.raises(ValueError, match="optimal_split_decoder"):
        dec_small.decode([0.2, 0.1], {0: 0.0, 1: 20.0, 2: 20.0}, split_mode="optimal")


# =============================================================================
# T06: THIẾU KHÁCH / TRÙNG KHÁCH / ID KHÁCH LẠ — PHÁT HIỆN ĐÚNG DANH SÁCH ID
# =============================================================================

def test_T06_validator_detects_exact_missing_duplicate_and_unknown_customer_ids():
    """
    T06: Kiểm tra RouteValidator phát hiện chính xác từng ID khách hàng bị thiếu, bị lặp hoặc ID lạ
    trên Toy Instance 12 điểm:
    - Ca 6a: Bỏ sót điểm 5 và điểm 12 -> missing_customer_ids == [5, 12].
    - Ca 6b: Điểm 1 và điểm 9 bị hai xe cùng thu gom -> duplicate_customer_ids == [1, 9].
    - Ca 6c: Xuất hiện điểm lạ ID=99 không thuộc tập khách 1..12 -> unknown_customer_ids == [99].
    """
    toy = DataLoader().load_toy_instance()
    validator = RouteValidator(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)

    # Ca 6a: Bỏ sót khách hàng ID 5 và ID 12
    routes_missing = [
        [0, 1, 2, 3, 4, 0],
        [0, 6, 7, 8, 0],
        [0, 9, 10, 11, 0],
    ]
    res_missing = validator.validate_detailed(
        routes=routes_missing,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_missing["is_valid"] is False
    assert ERROR_CUSTOMER_MISSING in res_missing["error_codes"]
    assert res_missing["error_details"]["missing_customer_ids"] == [5, 12]
    assert "[5, 12]" in " ".join(res_missing["messages"])

    # Ca 6b: Phục vụ lặp khách hàng ID 1 và ID 9
    routes_duplicate = [
        [0, 1, 2, 3, 4, 0],
        [0, 1, 5, 6, 7, 8, 9, 0],
        [0, 9, 10, 11, 12, 0],
    ]
    res_dup = validator.validate_detailed(
        routes=routes_duplicate,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_dup["is_valid"] is False
    assert ERROR_CUSTOMER_DUPLICATE in res_dup["error_codes"]
    assert res_dup["error_details"]["duplicate_customer_ids"] == [1, 9]
    assert "[1, 9]" in " ".join(res_dup["messages"])

    # Ca 6c: Xuất hiện ID khách hàng lạ 99
    demands_with_extra = dict(toy["demands"])
    demands_with_extra[99] = 10.0
    routes_unknown = [
        [0, 1, 2, 3, 4, 0],
        [0, 5, 6, 7, 8, 0],
        [0, 9, 10, 11, 12, 99, 0],
    ]
    res_unk = validator.validate_detailed(
        routes=routes_unknown,
        demands=demands_with_extra,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_unk["is_valid"] is False
    assert ERROR_UNKNOWN_CUSTOMER_ID in res_unk["error_codes"]
    assert res_unk["error_details"]["unknown_customer_ids"] == [99]


# =============================================================================
# T07: TUYẾN KHÔNG ĐÓNG DEPOT / CÓ 0 GIỮA TUYẾN / QUÁ TẢI / VƯỢT K / HƯỚNG ĐƯỜNG
# =============================================================================

def test_T07_validator_depot_rules_capacity_fleet_and_directed_edges():
    """
    T07: Kiểm tra toàn bộ các lỗi cấu trúc tuyến và tải trọng của RouteValidator:
    1. Tuyến không bắt đầu hoặc không kết thúc tại Depot 0 -> INVALID_DEPOT_TERMINAL.
    2. Tuyến có Depot 0 nằm giữa tuyến [0, 1, 2, 0, 3, 4, 0] -> INTERIOR_DEPOT_VISIT.
    3. Số tuyến có khách hàng (4 xe) vượt giới hạn đội xe K=3 -> FLEET_SIZE_EXCEEDED.
    4. Tuyến vượt sức chứa Q=200 kg, đơn điểm q_i > Q, hoặc demand âm/NaN -> OVER_CAPACITY,
       DEMAND_EXCEEDS_CAPACITY, NEGATIVE_OR_NAN_DEMAND.
    5. Ma trận đường 1 chiều: đi theo chiều hữu hạn d(u,v) < inf dù chiều ngược d(v,u) = inf vẫn VALID;
       đi vào cạnh đứt d(u,v) = inf báo UNREACHABLE_EDGE.
    """
    toy = DataLoader().load_toy_instance()
    validator = RouteValidator(capacity_q_max=TOY_CAPACITY_KG, depot_index=DEPOT_ID)

    # 1. Không đóng / mở tại Depot 0
    routes_bad_terminal = [
        [1, 2, 3, 4, 0],
        [0, 5, 6, 7, 8],
        [0, 9, 10, 11, 12, 0],
    ]
    res_term = validator.validate_detailed(
        routes=routes_bad_terminal,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_term["is_valid"] is False
    assert ERROR_INVALID_DEPOT_TERMINAL in res_term["error_codes"]
    assert res_term["error_details"]["invalid_terminal_routes"] == [1, 2]

    # 2. Có Depot 0 xuất hiện ở giữa tuyến [0, 1, 2, 0, 3, 4, 0]
    routes_interior_zero = [
        [0, 1, 2, 0, 3, 4, 0],
        [0, 5, 6, 7, 8, 0],
        [0, 9, 10, 11, 12, 0],
    ]
    res_interior = validator.validate_detailed(
        routes=routes_interior_zero,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_interior["is_valid"] is False
    assert ERROR_INTERIOR_DEPOT_VISIT in res_interior["error_codes"]
    assert res_interior["error_details"]["interior_depot_routes"][0]["positions"] == [3]

    # 3. Sử dụng 4 xe hoạt động khi K=3
    routes_four_active = [
        [0, 1, 2, 3, 0],
        [0, 4, 5, 6, 0],
        [0, 7, 8, 9, 0],
        [0, 10, 11, 12, 0],
    ]
    res_fleet = validator.validate_detailed(
        routes=routes_four_active,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_fleet["is_valid"] is False
    assert ERROR_FLEET_SIZE_EXCEEDED in res_fleet["error_codes"]
    assert res_fleet["active_vehicle_count"] == 4

    # 4a. Tuyến vượt tải trọng Q=200 kg (Xe 1 gom 1..6 = 30+45+25+40+35+50 = 225 kg > 200 kg)
    routes_overload = [
        [0, 1, 2, 3, 4, 5, 6, 0],
        [0, 7, 8, 9, 0],
        [0, 10, 11, 12, 0],
    ]
    res_over = validator.validate_detailed(
        routes=routes_overload,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_over["is_valid"] is False
    assert ERROR_OVER_CAPACITY in res_over["error_codes"]
    assert res_over["error_details"]["over_capacity_routes"][0]["load_kg"] == pytest.approx(225.0, abs=1e-6)

    # 4b. Đơn điểm vượt Q và demand âm
    bad_demands = dict(toy["demands"])
    bad_demands[2] = -15.0
    bad_demands[6] = 250.0
    res_bad_dmd = validator.validate_detailed(
        routes=[[0, 1, 2, 3, 4, 0], [0, 5, 6, 0], [0, 7, 8, 9, 10, 11, 12, 0]],
        demands=bad_demands,
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
    )
    assert res_bad_dmd["is_valid"] is False
    assert ERROR_NEGATIVE_OR_NAN_DEMAND in res_bad_dmd["error_codes"]
    assert ERROR_DEMAND_EXCEEDS_CAPACITY in res_bad_dmd["error_codes"]
    assert res_bad_dmd["error_details"]["invalid_demand_customer_ids"] == [2]
    assert res_bad_dmd["error_details"]["demand_exceeds_capacity_customer_ids"] == [6]

    # 5. Kiểm tra ma trận đường một chiều (không ép đối xứng)
    one_way_mat = np.array(
        [
            [0.0, 100.0, float("inf")],
            [float("inf"), 0.0, 120.0],
            [90.0, float("inf"), 0.0],
        ]
    )
    small_val = RouteValidator(capacity_q_max=100.0, depot_index=0)
    # Đi đúng chiều một chiều 0 -> 1 -> 2 -> 0: mọi cạnh đi qua đều hữu hạn => VALID
    ok_one_way = small_val.validate_detailed(
        routes=[[0, 1, 2, 0]],
        demands={0: 0.0, 1: 30.0, 2: 40.0},
        total_customers=2,
        max_vehicles=1,
        distance_matrix=one_way_mat,
    )
    assert ok_one_way["is_valid"] is True

    # Đi ngược chiều đường một chiều 0 -> 2 -> 1 -> 0: bị đứt ở (0->2), (2->1), (1->0) => UNREACHABLE_EDGE
    bad_one_way = small_val.validate_detailed(
        routes=[[0, 2, 1, 0]],
        demands={0: 0.0, 1: 30.0, 2: 40.0},
        total_customers=2,
        max_vehicles=1,
        distance_matrix=one_way_mat,
    )
    assert bad_one_way["is_valid"] is False
    assert ERROR_UNREACHABLE_EDGE in bad_one_way["error_codes"]
    assert len(bad_one_way["error_details"]["matrix_issues"]["unreachable_edges"]) == 3


# =============================================================================
# T10: XE STANDBY [0, 0] — TÁCH RIÊNG, KHÔNG ĐẾM LÀ XE HOẠT ĐỘNG
# =============================================================================

def test_T10_validator_standby_empty_routes_excluded_from_active_vehicles():
    """
    T10: Kiểm tra xử lý tuyến xe dự phòng rỗng [0, 0]:
    1. Trên Toy Instance (K=3): truyền 3 tuyến có khách + 2 tuyến dự phòng [0, 0] (tổng 5 phần tử danh sách).
       Validator phải tách đúng active_vehicle_count = 3 <= K=3 (VALID) và standby_vehicle_count = 2.
    2. Trên nghiệm chứng thực tế Phường Tây Thạnh (data/ward/processed/feasible_routes.json, K=4):
       Xe 1, Xe 2, Xe 3 có khách (tải 1475, 1475, 395 kg) và Xe 4 là [0, 0] dự phòng
       => active_vehicle_count = 3, standby_vehicle_count = 1, is_valid = True.
    """
    loader = DataLoader()

    # 1. Toy Instance kèm 2 tuyến [0, 0] dự phòng nhưng giới hạn K = 3
    toy = loader.load_toy_instance()
    val_toy = RouteValidator(capacity_q_max=toy["capacity_q_max"], depot_index=toy["depot_index"])
    routes_with_standby = [
        [0, 1, 2, 3, 4, 0],
        [0, 0],
        [0, 5, 6, 7, 8, 0],
        [0, 9, 10, 11, 12, 0],
        [0, 0],
    ]
    res_toy = val_toy.validate_detailed(
        routes=routes_with_standby,
        demands=toy["demands"],
        total_customers=12,
        capacity_q_max=TOY_CAPACITY_KG,
        max_vehicles=TOY_FLEET_K,
        distance_matrix=toy["distance_matrix"],
    )
    assert res_toy["is_valid"] is True
    assert res_toy["active_vehicle_count"] == 3
    assert res_toy["standby_vehicle_count"] == 2
    assert res_toy["standby_vehicles"] == [[0, 0], [0, 0]]

    # 2. Nghiệm chứng Phường Tây Thạnh (feasible_routes.json)
    ward = loader.load_case_study()
    witness_path = os.path.join(ROOT_DIR, "data", "ward", "processed", "feasible_routes.json")
    with open(witness_path, "r", encoding="utf-8") as f:
        ward_witness = json.load(f)

    ward_routes = [r["route"] for r in ward_witness["routes"]]
    val_ward = RouteValidator(capacity_q_max=ward["capacity_q_max"], depot_index=ward["depot_index"])
    res_ward = val_ward.validate_detailed(
        routes=ward_routes,
        demands=ward["demands"],
        total_customers=ward["dimension"],
        capacity_q_max=ward["capacity_q_max"],
        max_vehicles=ward["fleet_k"],
        distance_matrix=ward["distance_matrix"],
    )
    assert res_ward["is_valid"] is True
    assert res_ward["active_vehicle_count"] == 3
    assert res_ward["standby_vehicle_count"] == 1
    assert res_ward["active_route_loads"] == [1475.0, 1475.0, 395.0]


# =============================================================================
# T13: CVRPLIB + .SOL — KHỚP 100% BKS QUA ROUTEVALIDATOR & ROUTEEVALUATOR
# =============================================================================

@pytest.mark.parametrize("instance_name,expected_k,expected_bks", REPRESENTATIVE_CVRPLIB_CASES)
def test_T13_cvrplib_sol_matches_bks_via_validator_and_benchmark_evaluator(
    instance_name: str,
    expected_k: int,
    expected_bks: int,
):
    """
    T13: Nạp các bộ CVRPLIB đại diện (E-n33-k4, B-n50-k7, E-n51-k5) cùng file nghiệm chuẩn .sol,
    kiểm định qua RouteValidator mới (có kiểm tra ma trận EUC_2D nguyên và trần đội xe K)
    rồi tính điểm qua RouteEvaluator(benchmark_mode=True) => khớp tuyệt đối 100% với BKS công bố.
    """
    cvrp_loader = CVRPLIBLoader()
    inst = cvrp_loader.load_instance(instance_name)
    sol = cvrp_loader.load_solution(instance_name)
    assert sol is not None

    depot = inst["depot"]
    closed_routes = [
        [depot] + [int(node) for node in route if int(node) != depot] + [depot]
        for route in sol["routes"]
    ]

    validator = RouteValidator(capacity_q_max=inst["capacity"], depot_index=depot)
    val_res = validator.validate_detailed(
        routes=closed_routes,
        demands=inst["demand"],
        total_customers=inst["num_customers"],
        capacity_q_max=inst["capacity"],
        max_vehicles=expected_k,
        distance_matrix=inst["distance_matrix"],
    )
    assert val_res["is_valid"] is True
    assert val_res["error_codes"] == []
    assert val_res["active_vehicle_count"] == expected_k
    assert val_res["standby_vehicle_count"] == 0

    evaluator = RouteEvaluator(
        distance_matrix=inst["distance_matrix"],
        demands=inst["demand"],
        capacity_q_max=inst["capacity"],
        depot_index=depot,
        benchmark_mode=True,
        max_vehicles=expected_k,
    )
    eval_res = evaluator.evaluate_solution(closed_routes)
    assert eval_res["is_feasible"] is True
    assert eval_res["active_vehicles"] == expected_k
    assert eval_res["fitness"] == pytest.approx(float(expected_bks), abs=1e-9)
    assert int(round(sol["cost"])) == expected_bks

"""
Script Thực thi Toàn bộ Đầu ra Step 3 — Nhiệm vụ 2 (Vũ Thế Quang)
Đề tài: SFO-VND Green Waste Routing

Chức năng:
1. Bước 0.1 & 0.2: Khóa metadata đầu vào Step 2 (commit fc4f074, SHA-256 các file dữ liệu gốc/xử lý,
   phiên bản Python & thư viện) ra results/step3/step2_input_lock.json.
2. Công việc 3.8 & 3.9: Chạy Greedy Nearest Neighbor (có ràng buộc tải trọng Q và trần số xe K,
   tie-break ưu tiên ID nhỏ nhất, đúng chiều d(u, v)) trên:
   - Toy Instance 12 điểm (đối sánh với toy_feasible_routes.json) -> results/step3/greedy_toy.json
   - Case Study Phường Tây Thạnh 50 điểm (đối sánh với feasible_routes.json, xuất tuyến cho Nhiệm vụ 1
     tính C_ref, E_ref) -> results/step3/greedy_tay_thanh.json
   - 6 bộ Benchmark CVRPLIB chuẩn EUC_2D nint (kèm BKS, .sol tính lại và Gap%) -> results/step3/greedy_cvrplib_summary.json
   - Xuất bảng decision_trace & per_edge_trace dễ đọc -> results/step3/greedy_decision_trace.log
"""

import os
import sys
import json
import hashlib
import platform
import importlib.metadata
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.config import (
    DEFAULT_LAMBDA_WEIGHT,
    WARD_REF_COST_VND,
    WARD_REF_EMISSION_KG_CO2,
)
from src.core.data_loader import DataLoader
from src.core.evaluator import RouteEvaluator
from src.core.greedy_baseline import GreedyNearestNeighbor, BASELINE_BEFORE_NOTE

STEP3_OUT_DIR = os.path.join(ROOT_DIR, "results", "step3")
STEP2_LOCKED_COMMIT = "fc4f074"


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _pkg_version(pkg_name: str) -> str:
    try:
        return importlib.metadata.version(pkg_name)
    except Exception:
        return "not_installed"


def generate_step2_input_lock(loader: DataLoader) -> Dict[str, Any]:
    """Bước 0.1 & 0.2: Khóa danh mục dữ liệu đầu vào Step 2, kiểm tra Strict Validation và lưu JSON."""
    tracked_rel_paths = [
        "data/toy/toy_12_points.csv",
        "data/toy/toy_instance.json",
        "data/toy/toy_feasible_routes.json",
        "data/ward/raw/ward_boundary.geojson",
        "data/ward/raw/road_network.graphml",
        "data/ward/processed/collection_points.csv",
        "data/ward/processed/depot.csv",
        "data/ward/processed/vehicles.csv",
        "data/ward/processed/distance_matrix.csv",
        "data/ward/processed/scenario.json",
        "data/ward/processed/feasible_routes.json",
        "results/benchmark_metadata.csv",
        "data/benchmarks/raw/E-n33-k4.vrp",
        "data/benchmarks/raw/E-n33-k4.sol",
        "data/benchmarks/raw/B-n50-k7.vrp",
        "data/benchmarks/raw/B-n50-k7.sol",
        "data/benchmarks/raw/E-n51-k5.vrp",
        "data/benchmarks/raw/E-n51-k5.sol",
        "data/benchmarks/raw/A-n53-k7.vrp",
        "data/benchmarks/raw/A-n53-k7.sol",
        "data/benchmarks/raw/A-n60-k9.vrp",
        "data/benchmarks/raw/A-n60-k9.sol",
        "data/benchmarks/raw/E-n76-k7.vrp",
        "data/benchmarks/raw/E-n76-k7.sol",
    ]

    files_manifest: List[Dict[str, Any]] = []
    for rel in tracked_rel_paths:
        abs_p = os.path.join(ROOT_DIR, *rel.split("/"))
        if not os.path.exists(abs_p):
            raise FileNotFoundError(f"Thiếu tệp dữ liệu khóa Step 2: {rel}")
        files_manifest.append(
            {
                "path": rel,
                "size_bytes": os.path.getsize(abs_p),
                "sha256": _sha256_file(abs_p),
            }
        )

    # Xác nhận nạp thực tế qua Strict Validation của DataLoader
    toy_data = loader.load_toy_instance()
    ward_data = loader.load_case_study()

    vn_tz = timezone(timedelta(hours=7))
    payload = {
        "step2_locked_commit": STEP2_LOCKED_COMMIT,
        "locked_at": datetime.now(vn_tz).isoformat(timespec="seconds"),
        "environment": {
            "os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "python_version": platform.python_version(),
            "packages": {
                pkg: _pkg_version(pkg)
                for pkg in ["osmnx", "vrplib", "networkx", "geopandas", "pandas", "numpy", "pytest"]
            },
        },
        "strict_validation_policy": {
            "allow_dropna": False,
            "allow_demand_capping": False,
            "allow_haversine_fallback": False,
            "allow_zero_fill_missing_edges": False,
            "allow_implicit_unit_guessing": False,
        },
        "data_contract": {
            "toy_instance": {
                "name": toy_data["name"],
                "num_customers": toy_data["dimension"],
                "depot_index": toy_data["depot_index"],
                "fleet_k": toy_data["fleet_k"],
                "capacity_q_kg": toy_data["capacity_q_max"],
                "total_demand_kg": sum(toy_data["demands"].values()),
                "distance_unit": toy_data["distance_unit"],
            },
            "ward_case_study": {
                "name": ward_data["name"],
                "num_customers": ward_data["dimension"],
                "depot_index": ward_data["depot_index"],
                "fleet_k": ward_data["fleet_k"],
                "capacity_q_kg": ward_data["capacity_q_max"],
                "total_demand_kg": sum(ward_data["demands"].values()),
                "matrix_shape": list(ward_data["distance_matrix"].shape),
                "distance_unit": ward_data["distance_unit"],
                "sample_asymmetry_d01_vs_d10_m": [
                    float(ward_data["distance_matrix"][0, 1]),
                    float(ward_data["distance_matrix"][1, 0]),
                ],
            },
            "cvrplib_benchmarks": {
                "instances": ["E-n33-k4", "B-n50-k7", "E-n51-k5", "A-n53-k7", "A-n60-k9", "E-n76-k7"],
                "distance_unit": "EUC_2D_int (TSPLIB nint = floor(d + 0.5))",
                "co2_applied": False,
            },
        },
        "files_manifest": files_manifest,
    }

    out_file = os.path.join(STEP3_OUT_DIR, "step2_input_lock.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def run_greedy_toy(loader: DataLoader) -> Dict[str, Any]:
    """Chạy Greedy trên Toy Instance 12 điểm, chấm qua RouteEvaluator chính thức và so sánh với nghiệm chứng Step 2."""
    toy = loader.load_toy_instance()
    ev_toy = RouteEvaluator(
        distance_matrix=toy["distance_matrix"],
        demands=toy["demands"],
        capacity_q_max=toy["capacity_q_max"],
        depot_index=toy["depot_index"],
        max_vehicles=toy["fleet_k"],
        distance_unit=toy["distance_unit"],
        benchmark_mode=False,
    )
    greedy = GreedyNearestNeighbor(
        distance_matrix=toy["distance_matrix"],
        demands=toy["demands"],
        capacity_q_max=toy["capacity_q_max"],
        max_vehicles=toy["fleet_k"],
        depot_index=toy["depot_index"],
        distance_unit=toy["distance_unit"],
        evaluator=ev_toy,
    )
    res = greedy.solve(customer_ids=toy["customer_ids"], max_vehicles=toy["fleet_k"])

    witness = toy.get("feasible_witness") or {}
    witness_routes = [r["full_path"] for r in witness.get("routes", [])]
    witness_eval = ev_toy.evaluate_solution(witness_routes) if witness_routes else {}
    witness_dist = float(witness.get("total_distance", 309.36))

    payload = {
        "instance_name": toy["name"],
        "step2_locked_commit": STEP2_LOCKED_COMMIT,
        "baseline_note": BASELINE_BEFORE_NOTE,
        "config": {
            "num_customers": toy["dimension"],
            "depot_index": toy["depot_index"],
            "K_available": toy["fleet_k"],
            "capacity_Q_kg": toy["capacity_q_max"],
            "distance_unit": toy["distance_unit"],
            "tie_break_rule": "Ưu tiên point_id nhỏ hơn khi d(current, candidate) bằng nhau",
        },
        "summary": {
            "status": res["status"],
            "is_valid": res["is_valid"],
            "K_available": res["max_vehicles"],
            "K_active": res["active_vehicle_count"],
            "K_standby": res["standby_vehicle_count"],
            "total_load_kg": res["total_load_kg"],
            "total_distance_m": res["total_distance"],
            "total_distance_km": res["total_distance_km"],
            "fuel_liters": round(res["total_fuel_liters"], 6),
            "co2_kg": round(res["total_co2_kg"], 6),
            "fuel_cost_vnd": round(res["fuel_cost_vnd"], 2),
            "fixed_cost_vnd": round(res["fixed_cost_vnd"], 2),
            "total_cost_vnd": round(res["total_cost_vnd"], 2),
            "runtime_seconds": round(res["runtime_seconds"], 6),
        },
        "comparison_vs_step2_witness": {
            "step2_witness_routes": witness_routes,
            "step2_witness_is_valid": witness_eval.get("is_valid", True),
            "step2_witness_distance_m": witness_dist,
            "step2_witness_fuel_liters": round(float(witness_eval.get("total_fuel_liters", 0.0)), 6),
            "step2_witness_co2_kg": round(float(witness_eval.get("total_co2_kg", 0.0)), 6),
            "step2_witness_total_cost_vnd": round(float(witness_eval.get("total_cost_vnd", 0.0)), 2),
            "greedy_routes": res["routes"],
            "greedy_distance_m": res["total_distance"],
            "greedy_fuel_liters": round(res["total_fuel_liters"], 6),
            "greedy_co2_kg": round(res["total_co2_kg"], 6),
            "greedy_total_cost_vnd": round(res["total_cost_vnd"], 2),
            "distance_diff_m": round(res["total_distance"] - witness_dist, 4),
            "distance_diff_pct": round((res["total_distance"] - witness_dist) / witness_dist * 100.0, 2),
        },
        "routes": res["routes"],
        "per_edge_trace": res["per_edge_trace"],
        "decision_trace": res["decision_trace"],
    }

    out_file = os.path.join(STEP3_OUT_DIR, "greedy_toy.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def run_greedy_tay_thanh(loader: DataLoader) -> Dict[str, Any]:
    """Chạy Greedy trên Case Study Phường Tây Thạnh (50 điểm, ma trận 51x51 có hướng), chấm qua RouteEvaluator và đối sánh Step 2."""
    ward = loader.load_case_study()
    ev_ward = RouteEvaluator(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        depot_index=ward["depot_index"],
        max_vehicles=ward["fleet_k"],
        distance_unit=ward["distance_unit"],
        benchmark_mode=False,
        c_ref=WARD_REF_COST_VND,
        e_ref=WARD_REF_EMISSION_KG_CO2,
        lambda_weight=DEFAULT_LAMBDA_WEIGHT,
    )
    greedy = GreedyNearestNeighbor(
        distance_matrix=ward["distance_matrix"],
        demands=ward["demands"],
        capacity_q_max=ward["capacity_q_max"],
        max_vehicles=ward["fleet_k"],
        depot_index=ward["depot_index"],
        distance_unit=ward["distance_unit"],
        evaluator=ev_ward,
    )
    res = greedy.solve(customer_ids=ward["customer_ids"], max_vehicles=ward["fleet_k"])

    witness_path = os.path.join(ROOT_DIR, "data", "ward", "processed", "feasible_routes.json")
    with open(witness_path, "r", encoding="utf-8") as f:
        witness = json.load(f)

    # Đánh giá nghiệm chứng Step 2 (bao gồm tuyến standby [0, 0]) trực tiếp qua RouteEvaluator chính thức
    witness_all_routes = [r["route"] for r in witness["routes"]]
    witness_eval = ev_ward.evaluate_solution(witness_all_routes)
    witness_dist_m = round(float(witness_eval["total_distance_m"]), 1)

    payload = {
        "instance_name": ward["name"],
        "step2_locked_commit": STEP2_LOCKED_COMMIT,
        "baseline_note": BASELINE_BEFORE_NOTE,
        "evaluator_integration_note": (
            "Đã tích hợp và chấm điểm trực tiếp bằng RouteEvaluator (distance_unit='m', benchmark_mode=False, "
            f"lambda={DEFAULT_LAMBDA_WEIGHT}, C_ref={WARD_REF_COST_VND} VND, E_ref={WARD_REF_EMISSION_KG_CO2} kg CO2). "
            "Tuyến dự phòng [0, 0] được tách khỏi K_active và không bị tính chi phí cố định c_fixed."
        ),
        "config": {
            "num_customers": ward["dimension"],
            "depot_index": ward["depot_index"],
            "K_available": ward["fleet_k"],
            "capacity_Q_kg": ward["capacity_q_max"],
            "distance_unit": ward["distance_unit"],
            "lambda_weight": DEFAULT_LAMBDA_WEIGHT,
            "C_ref_vnd": WARD_REF_COST_VND,
            "E_ref_kg_co2": WARD_REF_EMISSION_KG_CO2,
            "tie_break_rule": "Ưu tiên point_id nhỏ hơn khi d(current, candidate) bằng nhau",
        },
        "summary": {
            "status": res["status"],
            "is_valid": res["is_valid"],
            "K_available": res["max_vehicles"],
            "K_active": res["active_vehicle_count"],
            "K_standby": res["standby_vehicle_count"],
            "total_load_kg": res["total_load_kg"],
            "total_distance_m": res["total_distance"],
            "total_distance_km": res["total_distance_km"],
            "fuel_liters": round(res["total_fuel_liters"], 6),
            "co2_kg": round(res["total_co2_kg"], 6),
            "fuel_cost_vnd": round(res["fuel_cost_vnd"], 2),
            "fixed_cost_vnd": round(res["fixed_cost_vnd"], 2),
            "total_cost_vnd": round(res["total_cost_vnd"], 2),
            "f_ward_normalized": round(float(res["fitness"]), 6),
            "runtime_seconds": round(res["runtime_seconds"], 6),
        },
        "comparison_vs_step2_feasible_witness": {
            "step2_witness": {
                "is_valid": witness_eval["is_valid"],
                "K_available": witness["number_of_vehicles"],
                "K_active": witness_eval["active_vehicles"],
                "K_standby": witness_eval["standby_vehicles"],
                "total_load_kg": witness["total_demand_kg"],
                "total_distance_m": witness_dist_m,
                "total_distance_km": round(float(witness_eval["total_distance_km"]), 6),
                "fuel_liters": round(float(witness_eval["total_fuel_liters"]), 6),
                "co2_kg": round(float(witness_eval["total_co2_kg"]), 6),
                "fuel_cost_vnd": round(float(witness_eval["fuel_cost_vnd"]), 2),
                "fixed_cost_vnd": round(float(witness_eval["fixed_cost_vnd"]), 2),
                "total_cost_vnd": round(float(witness_eval["total_cost_vnd"]), 2),
                "f_ward_normalized": round(float(witness_eval["fitness"]), 6),
                "route_loads_kg": [r["route_load_kg"] for r in witness["routes"]],
            },
            "greedy_baseline_before": {
                "is_valid": res["is_valid"],
                "K_available": res["max_vehicles"],
                "K_active": res["active_vehicle_count"],
                "K_standby": res["standby_vehicle_count"],
                "total_load_kg": res["total_load_kg"],
                "total_distance_m": res["total_distance"],
                "total_distance_km": res["total_distance_km"],
                "fuel_liters": round(res["total_fuel_liters"], 6),
                "co2_kg": round(res["total_co2_kg"], 6),
                "fuel_cost_vnd": round(res["fuel_cost_vnd"], 2),
                "fixed_cost_vnd": round(res["fixed_cost_vnd"], 2),
                "total_cost_vnd": round(res["total_cost_vnd"], 2),
                "f_ward_normalized": round(float(res["fitness"]), 6),
                "route_loads_kg": [rt["route_load_kg"] for rt in res["per_edge_trace"]],
            },
            "distance_reduction_m": round(witness_dist_m - res["total_distance"], 2),
            "distance_reduction_pct": round((witness_dist_m - res["total_distance"]) / witness_dist_m * 100.0, 2),
            "co2_reduction_kg": round(float(witness_eval["total_co2_kg"]) - res["total_co2_kg"], 6),
            "cost_reduction_vnd": round(float(witness_eval["total_cost_vnd"]) - res["total_cost_vnd"], 2),
        },
        "routes": res["routes"],
        "per_edge_trace": res["per_edge_trace"],
        "decision_trace": res["decision_trace"],
    }

    out_file = os.path.join(STEP3_OUT_DIR, "greedy_tay_thanh.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def run_greedy_cvrplib(loader: DataLoader) -> Dict[str, Any]:
    """Chạy Greedy trên 6 bộ CVRPLIB chuẩn EUC_2D (nint), đối chiếu BKS và tính Gap(%)."""
    instance_names = ["E-n33-k4", "B-n50-k7", "E-n51-k5", "A-n53-k7", "A-n60-k9", "E-n76-k7"]
    results_list: List[Dict[str, Any]] = []

    for name in instance_names:
        inst = loader.load_cvrplib_instance(name)
        raw_inst = loader.cvrp_loader.load_instance(name)
        sol = loader.cvrp_loader.load_solution(name)
        ver = loader.cvrp_loader.verify_solution_cost(raw_inst, sol) if sol else {}

        bks_cost = float(ver.get("published_cost", 0.0))
        recalc_sol_cost = float(ver.get("recalculated_cost", 0.0))

        # Chạy Greedy với trần cứng K của đề bài CVRPLIB
        greedy_strict = GreedyNearestNeighbor(
            distance_matrix=inst["distance_matrix"],
            demands=inst["demands"],
            capacity_q_max=inst["capacity_q_max"],
            max_vehicles=inst["fleet_k"],
            depot_index=inst["depot_index"],
            distance_unit="EUC_2D_int",
        )
        res_strict = greedy_strict.solve(customer_ids=inst["customer_ids"], max_vehicles=inst["fleet_k"])

        gap_pct = None
        unconstrained_diagnostic = None
        if res_strict["status"] == "FEASIBLE" and bks_cost > 0:
            gap_pct = round((res_strict["total_distance"] - bks_cost) / bks_cost * 100.0, 2)
        else:
            # Ghi chú chẩn đoán giới hạn tham lam (theo Công việc 3.9 mục 5): cần bao nhiêu xe nếu không siết K
            greedy_diag = GreedyNearestNeighbor(
                distance_matrix=inst["distance_matrix"],
                demands=inst["demands"],
                capacity_q_max=inst["capacity_q_max"],
                max_vehicles=None,
                depot_index=inst["depot_index"],
                distance_unit="EUC_2D_int",
            )
            res_diag = greedy_diag.solve(customer_ids=inst["customer_ids"], max_vehicles=None)
            unconstrained_diagnostic = {
                "vehicles_needed_by_pure_greedy": res_diag["active_vehicle_count"],
                "unconstrained_distance_euc2d_int": res_diag["total_distance"],
                "note": (
                    f"Do độ lấp đầy đội xe rất sát biên ({sum(inst['demands'].values()):.0f}/{inst['fleet_k']*inst['capacity_q_max']:.0f}), "
                    f"chiến lược tham lam cục bộ cần {res_diag['active_vehicle_count']} xe > K={inst['fleet_k']}, "
                    f"nên ở chế độ chuẩn siết K={inst['fleet_k']} hệ thống trung thực trả INFEASIBLE."
                ),
            }

        results_list.append(
            {
                "instance": name,
                "num_customers": inst["dimension"],
                "K_available": inst["fleet_k"],
                "capacity_Q": inst["capacity_q_max"],
                "total_demand": sum(inst["demands"].values()),
                "fleet_utilization_bound_pct": round(
                    sum(inst["demands"].values()) / (inst["fleet_k"] * inst["capacity_q_max"]) * 100.0, 2
                ),
                "distance_convention": "TSPLIB EUC_2D integer (nint = floor(sqrt(dx^2 + dy^2) + 0.5))",
                "bks_published": int(bks_cost),
                "sol_recalculated_int": int(recalc_sol_cost),
                "sol_matches_bks": bool(ver.get("is_match", False)),
                "greedy_strict_status": res_strict["status"],
                "greedy_is_valid": res_strict["is_valid"],
                "greedy_K_active": res_strict["active_vehicle_count"],
                "greedy_distance_int": int(res_strict["total_distance"]) if res_strict["status"] == "FEASIBLE" else None,
                "gap_vs_bks_pct": gap_pct,
                "unserved_customers_if_infeasible": res_strict["unserved_customers"],
                "infeasible_reason": res_strict["infeasible_reason"],
                "greedy_routes_if_feasible": res_strict["routes"] if res_strict["status"] == "FEASIBLE" else [],
                "diagnostic_if_infeasible": unconstrained_diagnostic,
                "runtime_seconds": round(res_strict["runtime_seconds"], 6),
            }
        )

    payload = {
        "step2_locked_commit": STEP2_LOCKED_COMMIT,
        "note": (
            "Đánh giá ở chế độ Benchmark CVRPLIB thuần khoảng cách nguyên EUC_2D (tuyệt đối không áp CO2 hay tiền VND). "
            "Gap(%) = 100 * (D_greedy - D_BKS) / D_BKS chỉ là khoảng cách tham khảo của baseline tham lam trước khi cài SFO-VND."
        ),
        "instances": results_list,
    }

    out_file = os.path.join(STEP3_OUT_DIR, "greedy_cvrplib_summary.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def write_human_readable_trace_log(toy_res: Dict[str, Any], ward_res: Dict[str, Any]) -> str:
    """Xuất file log trace quyết định rõ ràng phục vụ đối chiếu và trích vào Mục 10.2 báo cáo."""
    lines: List[str] = []
    lines.append("=" * 95)
    lines.append("NHẬT KÝ QUYẾT ĐỊNH CHỌN ĐIỂM CỦA GREEDY BASELINE (DECISION TRACE — STEP 3)")
    lines.append(f"Ghi chú: {BASELINE_BEFORE_NOTE}")
    lines.append("=" * 95)

    lines.append("\n[PHẦN 1] TOY INSTANCE 12 ĐIỂM (K=3, Q=200.0 kg) — TOÀN BỘ TRACE QUYẾT ĐỊNH:")
    lines.append("-" * 95)
    for step in toy_res["decision_trace"]:
        cands_str = ", ".join(
            f"{c['point_id']}(d={c['directed_distance']}m, q={c['demand_kg']}kg)"
            for c in step["top_feasible_candidates"][:4]
        ) or "Không còn ứng viên vừa tải"
        lines.append(
            f"Bước {step['step']:02d} | Xe #{step['vehicle_id']} tại nút {step['current_node']:2d} "
            f"| Ứng viên gần nhất: [{cands_str}] "
            f"-> Chọn: {step['chosen_node']:2d} (d={step['chosen_distance']:.2f}m, q={step['chosen_demand_kg']:.1f}kg) "
            f"| Tải còn lại: {step['remaining_capacity_after_kg']:.1f}kg | Lý do: {step['reason']}"
        )

    lines.append("\n[PHẦN 2] CASE STUDY PHƯỜNG TÂY THẠNH 50 ĐIỂM (K=4, Q=1500.0 kg) — 15 BƯỚC ĐẦU TIÊN:")
    lines.append("-" * 95)
    for step in ward_res["decision_trace"][:15]:
        cands_str = ", ".join(
            f"{c['point_id']}(d={c['directed_distance']}m, q={c['demand_kg']}kg)"
            for c in step["top_feasible_candidates"][:4]
        ) or "Không còn ứng viên vừa tải"
        lines.append(
            f"Bước {step['step']:02d} | Xe #{step['vehicle_id']} tại nút {step['current_node']:2d} "
            f"| Top ứng viên đủ tải: [{cands_str}] "
            f"-> Chọn: {step['chosen_node']:2d} (d={step['chosen_distance']:.1f}m, q={step['chosen_demand_kg']:.1f}kg) "
            f"| Tải còn lại: {step['remaining_capacity_after_kg']:.1f}kg | Lý do: {step['reason']}"
        )

    lines.append("\n[PHẦN 3] TỔNG HỢP TUYẾN GREEDY PHƯỜNG TÂY THẠNH:")
    lines.append("-" * 95)
    for rt in ward_res["per_edge_trace"]:
        lines.append(
            f"  Xe #{rt['vehicle_id']}: {rt['num_customers']} khách | "
            f"Tải = {rt['route_load_kg']:.1f}/{rt['capacity_kg']:.1f} kg ({rt['utilization_pct']:.1f}%) | "
            f"Quãng đường = {rt['route_distance']:.1f} m ({rt['route_distance_km']:.3f} km) | "
            f"Tuyến: {rt['route']}"
        )

    out_log = os.path.join(STEP3_OUT_DIR, "greedy_decision_trace.log")
    with open(out_log, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_log


def main() -> None:
    os.makedirs(STEP3_OUT_DIR, exist_ok=True)
    loader = DataLoader()

    print("[1/4] Đang khóa đầu vào Step 2 (step2_input_lock.json)...")
    lock_info = generate_step2_input_lock(loader)
    print(f" -> Đã khóa {len(lock_info['files_manifest'])} tệp từ commit {lock_info['step2_locked_commit']}.")

    print("[2/4] Đang chạy Greedy Baseline trên Toy Instance 12 điểm...")
    toy_res = run_greedy_toy(loader)
    print(
        f" -> Toy Greedy: status={toy_res['summary']['status']}, K_active={toy_res['summary']['K_active']}/{toy_res['summary']['K_available']}, "
        f"D={toy_res['summary']['total_distance_m']} m (Witness Step 2: {toy_res['comparison_vs_step2_witness']['step2_witness_distance_m']} m)"
    )

    print("[3/4] Đang chạy Greedy Baseline trên Case Study Phường Tây Thạnh 50 điểm...")
    ward_res = run_greedy_tay_thanh(loader)
    print(
        f" -> Tây Thạnh Greedy: status={ward_res['summary']['status']}, K_active={ward_res['summary']['K_active']}/{ward_res['summary']['K_available']}, "
        f"Load={ward_res['summary']['total_load_kg']} kg, D={ward_res['summary']['total_distance_m']} m "
        f"({ward_res['summary']['total_distance_km']} km)"
    )

    print("[4/4] Đang chạy Greedy Baseline trên 6 bộ CVRPLIB Benchmark...")
    cvrp_res = run_greedy_cvrplib(loader)
    for item in cvrp_res["instances"]:
        print(
            f"   * {item['instance']:<10} | K={item['K_available']}, Q={item['capacity_Q']:<6} | "
            f"BKS={item['bks_published']:<5} | .sol={item['sol_recalculated_int']:<5} | "
            f"Greedy={str(item['greedy_distance_int']):<6} ({item['greedy_strict_status']}) | Gap={item['gap_vs_bks_pct']}%"
        )

    trace_path = write_human_readable_trace_log(toy_res, ward_res)
    print(f"\n[HOÀN TẤT] Đã lưu đầy đủ JSON & log trace tại: {STEP3_OUT_DIR} ({os.path.basename(trace_path)})")


if __name__ == "__main__":
    main()

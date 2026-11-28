"""
Module Đọc và Tiền Xử lý Dữ liệu Định tuyến (Data Loader Module)
Đề tài: Tối ưu hóa lộ trình thu gom rác thải đô thị bằng thuật toán lai SFO-VND
Quy chuẩn: Step 2 & Step 3 - Chuẩn hóa, khóa dữ liệu và hợp đồng đơn vị tường minh

Hỗ trợ:
- Đọc bộ dữ liệu chuẩn CVRPLIB (.vrp, .sol) thông qua CVRPLIBLoader và vrplib.
- Đọc bộ dữ liệu Toy Instance 12 điểm (data/toy/) phục vụ kiểm thử tính tay & unit tests.
- Đọc bộ dữ liệu Case Study cấp phường chuẩn hóa (data/ward/processed/) giữ nguyên đơn vị gốc mét ('m').
- Kiểm định nghiêm ngặt (Strict Validation): từ chối NaN/Null, ID trùng, demand âm/vượt tải,
  đường chéo khác 0, khoảng cách âm/vô cực, thiếu file hoặc sai kích thước ma trận OSMnx
  (tuyệt đối không dùng Haversine fallback và không đoán đơn vị bằng trung bình cộng).
"""

import os
import re
import json
from typing import Dict, Tuple, Any, Optional, List
import numpy as np
import pandas as pd

from ..config import DEPOT_INDEX, CAPACITY_Q_MAX
from .cvrplib_loader import CVRPLIBLoader


class DataLoader:
    """
    Lớp quản trị và kiểm định dữ liệu bài toán định tuyến (Data Layer).
    """

    def __init__(self, depot_index: int = DEPOT_INDEX):
        self.depot_index = int(depot_index)
        self.cvrp_loader = CVRPLIBLoader()

    def preprocess_case_study_data(
        self,
        points_df: pd.DataFrame,
        dist_matrix: np.ndarray,
        capacity_q_max: float = CAPACITY_Q_MAX
    ) -> Tuple[pd.DataFrame, np.ndarray]:
        """
        Hàm kiểm định và tiền xử lý dữ liệu thực tế nghiêm ngặt (Strict Validation).
        Tuân thủ nguyên tắc trung thực khoa học:
        - Không tự ý xóa dòng khuyết dữ liệu (dropna).
        - Không tự ý cắt giảm/gán đè demand khi vượt tải (gây mất mát lượng rác).
        - Không tự ý tái tạo ma trận bằng khoảng cách đối xứng Haversine hoặc sửa đường chéo/ô lỗi thành 0.
        """
        df = points_df.copy()

        # Chuẩn hóa tên cột tọa độ và nhu cầu (hỗ trợ cả lat/lon cho Phường và x/y cho Toy)
        if "latitude" in df.columns and "lat" not in df.columns:
            df["lat"] = df["latitude"]
        if "longitude" in df.columns and "lon" not in df.columns:
            df["lon"] = df["longitude"]
        if "demand_kg" in df.columns and "demand" not in df.columns:
            df["demand"] = df["demand_kg"]

        coord_cols = ["lat", "lon"] if ("lat" in df.columns and "lon" in df.columns) else (
            ["x", "y"] if ("x" in df.columns and "y" in df.columns) else []
        )
        required_check_cols = coord_cols + ["demand"]
        for col in required_check_cols:
            if col not in df.columns:
                raise ValueError(f"Lỗi dữ liệu đầu vào: Thiếu cột bắt buộc '{col}' trong bảng điểm thu gom.")

        # Kiểm tra khuyết dữ liệu: Báo lỗi nghiêm ngặt thay vì tự động xóa dòng (dropna)
        missing_mask = df[required_check_cols].isna().any(axis=1)
        if missing_mask.any():
            missing_ids = (
                df.loc[missing_mask, "point_id"].tolist()
                if "point_id" in df.columns
                else df.index[missing_mask].tolist()
            )
            raise ValueError(
                f"Lỗi dữ liệu đầu vào: Phát hiện {int(missing_mask.sum())} điểm chứa giá trị rỗng (NaN/Null) tại các điểm {missing_ids}. "
                f"Yêu cầu làm sạch và bổ sung đầy đủ dữ liệu gốc, không tự ý drop làm mất điểm thu gom!"
            )

        # Kiểm tra Depot và khóa chính trùng lặp
        if "point_id" in df.columns:
            if df["point_id"].duplicated().any():
                dup_ids = df.loc[df["point_id"].duplicated(), "point_id"].unique().tolist()
                raise ValueError(f"Lỗi dữ liệu: Phát hiện khóa chính point_id bị trùng lặp: {dup_ids}.")
            if self.depot_index not in df["point_id"].values:
                raise ValueError(
                    f"Lỗi dữ liệu: Không tìm thấy trạm tập kết Depot với ID={self.depot_index} trong file."
                )

        # Kiểm tra miền giá trị demand: không âm, depot = 0, khách không vượt sức chứa xe Q_max
        negative_points = []
        overloaded_points = []
        for idx, row in df.iterrows():
            pt_id = int(row.get("point_id", idx))
            dmd = float(row["demand"])
            if np.isnan(dmd) or np.isinf(dmd):
                raise ValueError(f"Lỗi dữ liệu tải trọng: Demand tại điểm {pt_id} không hữu hạn ({dmd}).")
            if dmd < 0.0:
                negative_points.append((pt_id, dmd))
            elif pt_id == self.depot_index and abs(dmd) > 1e-9:
                raise ValueError(f"Lỗi dữ liệu Depot: Depot ID={self.depot_index} phải có demand = 0.0 kg (nhận {dmd}).")
            elif pt_id != self.depot_index and dmd > capacity_q_max:
                overloaded_points.append((pt_id, dmd))

        if negative_points:
            detail_neg = ", ".join([f"Điểm {p}: {d} kg" for p, d in negative_points])
            raise ValueError(f"Lỗi dữ liệu tải trọng: Phát hiện nhu cầu rác âm bất hợp lệ ({detail_neg}).")

        if overloaded_points:
            detail_str = ", ".join([f"Điểm {p}: {d} kg > {capacity_q_max} kg" for p, d in overloaded_points])
            raise ValueError(
                f"Lỗi dữ liệu tải trọng: Phát hiện các điểm vượt quá sức chứa phương tiện ({detail_str}). "
                f"Không tự ý cắt giảm demand làm thất thoát khối lượng rác! "
                f"Yêu cầu áp dụng Customer Splitting (tách thành nhiều chuyến gom bổ sung) hoặc tăng tải trọng xe Q."
            )

        # Ma trận khoảng cách: Kiểm tra nghiêm ngặt kích thước, cấm tự ý nội suy bằng Haversine
        clean_matrix = np.asarray(dist_matrix, dtype=float).copy()
        n = len(df)
        if clean_matrix.ndim != 2 or clean_matrix.shape[0] != n or clean_matrix.shape[1] != n:
            raise ValueError(
                f"Lỗi ma trận khoảng cách: Kích thước ma trận ({clean_matrix.shape}) không khớp với số điểm ({n}). "
                f"Tuyệt đối không tự động tái tạo bằng Haversine (vì Haversine là đối xứng, không phản ánh đường 1 chiều, vòng xoay của OSMnx). "
                f"Yêu cầu trích xuất lại ma trận Dijkstra có hướng từ đồ thị OSMnx!"
            )

        # Kiểm tra nghiêm ngặt giá trị NaN/Inf TRƯỚC (cấm tự gán bằng 0)
        if np.any(np.isnan(clean_matrix)) or np.any(np.isinf(clean_matrix)):
            bad_indices = np.argwhere(np.isnan(clean_matrix) | np.isinf(clean_matrix))
            pairs_str = ", ".join([f"({int(u)}->{int(v)})" for u, v in bad_indices[:10]])
            raise ValueError(
                f"Lỗi ma trận khoảng cách (UNREACHABLE_EDGE): Phát hiện {len(bad_indices)} cặp điểm không có đường đi (NaN/Inf): {pairs_str}. "
                f"Tuyệt đối không tự động gán bằng 0 hoặc thay bằng Haversine!"
            )

        if np.any(clean_matrix < 0.0):
            raise ValueError("Lỗi ma trận khoảng cách: Tồn tại khoảng cách âm bất hợp lệ.")

        # Kiểm tra đường chéo chính phải bằng 0.0 (không tự ý sửa ngầm nếu dữ liệu sai)
        diag_vals = np.diag(clean_matrix)
        if not np.allclose(diag_vals, 0.0, atol=1e-9):
            bad_diag = [int(i) for i, val in enumerate(diag_vals) if abs(val) > 1e-9]
            raise ValueError(
                f"Lỗi ma trận khoảng cách: Đường chéo chính d(i, i) khác 0 tại các chỉ số {bad_diag}."
            )

        return df, clean_matrix

    def load_case_study(
        self,
        points_csv_path: Optional[str] = None,
        distance_matrix_csv_path: Optional[str] = None,
        scenario_json_path: Optional[str] = None,
        distance_unit: str = "m"
    ) -> Dict[str, Any]:
        """
        Đọc bộ dữ liệu Case Study Phường thực tế (data/ward/processed/):
        - Giữ nguyên ma trận khoảng cách gốc theo đơn vị mét ('m') từ ma trận Dijkstra có hướng OSMnx.
        - Không dùng quy tắc đoán đơn vị ngầm (như np.mean > 50.0); lưu tường minh distance_unit='m'.
        """
        current_dir = os.path.dirname(os.path.abspath(__file__))
        root_dir = os.path.abspath(os.path.join(current_dir, "..", ".."))
        proc_dir = os.path.join(root_dir, "data", "ward", "processed")

        if points_csv_path is None:
            default_pts = os.path.join(proc_dir, "collection_points.csv")
            if os.path.exists(default_pts):
                points_csv_path = default_pts

        if not points_csv_path or not os.path.exists(points_csv_path):
            raise FileNotFoundError(f"Không tìm thấy file danh sách điểm thu gom: {points_csv_path}")

        if distance_matrix_csv_path is None:
            default_matrix = os.path.join(proc_dir, "distance_matrix.csv")
            if os.path.exists(default_matrix):
                distance_matrix_csv_path = default_matrix

        if not distance_matrix_csv_path or not os.path.exists(distance_matrix_csv_path):
            raise FileNotFoundError(
                f"Không tìm thấy file ma trận khoảng cách đường bộ có hướng: {distance_matrix_csv_path}. "
                f"Tuyệt đối không dùng khoảng cách đường chim bay Haversine thay thế! "
                f"Yêu cầu chạy script src/map/extract_map.py để trích xuất ma trận Dijkstra từ đồ thị OSMnx."
            )

        if scenario_json_path is None:
            default_scen = os.path.join(proc_dir, "scenario.json")
            if os.path.exists(default_scen):
                scenario_json_path = default_scen

        scenario_meta: Dict[str, Any] = {}
        if scenario_json_path and os.path.exists(scenario_json_path):
            with open(scenario_json_path, "r", encoding="utf-8") as f:
                scenario_meta = json.load(f)

        fleet_k = int(scenario_meta.get("K", 4))
        capacity_q = float(scenario_meta.get("Q", CAPACITY_Q_MAX))
        seed = scenario_meta.get("seed", 42)

        unit_norm = distance_unit.strip().lower()
        if unit_norm in ("meter", "meters", "m"):
            unit_norm = "m"
        elif unit_norm in ("kilometer", "kilometers", "km"):
            unit_norm = "km"
        else:
            raise ValueError(f"Đơn vị khoảng cách không hợp lệ: '{distance_unit}' (chỉ chấp nhận 'm' hoặc 'km').")

        points_df = pd.read_csv(points_csv_path)
        dist_matrix_raw = pd.read_csv(distance_matrix_csv_path, header=None).to_numpy(dtype=float)

        # Kiểm định nghiêm ngặt dữ liệu (Strict Validation)
        points_df, dist_matrix_clean = self.preprocess_case_study_data(
            points_df, dist_matrix_raw, capacity_q_max=capacity_q
        )

        # Giữ ma trận gốc theo đúng đơn vị khai báo (mặc định: mét 'm' từ OSMnx Dijkstra)
        if unit_norm == "m":
            dist_matrix_m = dist_matrix_clean
            dist_matrix_km = dist_matrix_clean / 1000.0
        else:
            dist_matrix_km = dist_matrix_clean
            dist_matrix_m = dist_matrix_clean * 1000.0

        demands = {int(k): float(v) for k, v in points_df.set_index("point_id")["demand"].to_dict().items()}
        customer_ids = [int(pid) for pid in points_df["point_id"].tolist() if int(pid) != self.depot_index]
        dimension = len(customer_ids)

        return {
            "name": scenario_meta.get("ward_name", os.path.basename(points_csv_path)),
            "points_df": points_df,
            "distance_matrix": dist_matrix_m,
            "distance_matrix_m": dist_matrix_m,
            "distance_matrix_km": dist_matrix_km,
            "distance_unit": "m",
            "demands": demands,
            "customer_ids": customer_ids,
            "dimension": dimension,
            "num_points": len(points_df),
            "fleet_k": fleet_k,
            "capacity_q_max": capacity_q,
            "depot_index": self.depot_index,
            "seed": seed,
            "points_file": points_csv_path,
            "matrix_file": distance_matrix_csv_path,
            "scenario_file": scenario_json_path,
        }

    def load_toy_instance(self, toy_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Đọc và kiểm định nghiêm ngặt bộ dữ liệu Toy Instance 12 điểm (data/toy/):
        - Đọc toy_12_points.csv, toy_instance.json và toy_feasible_routes.json (nếu có).
        - Áp dụng cùng chuẩn Strict Validation như dữ liệu cấp phường.
        - Trả về cấu trúc chuẩn có distance_unit='m', fleet_k=3, capacity_q_max=200.0.
        """
        if toy_dir is None:
            current_dir = os.path.dirname(os.path.abspath(__file__))
            root_dir = os.path.abspath(os.path.join(current_dir, "..", ".."))
            toy_dir = os.path.join(root_dir, "data", "toy")

        csv_path = os.path.join(toy_dir, "toy_12_points.csv")
        json_path = os.path.join(toy_dir, "toy_instance.json")
        witness_path = os.path.join(toy_dir, "toy_feasible_routes.json")

        if not os.path.exists(csv_path):
            raise FileNotFoundError(f"Không tìm thấy file điểm Toy Instance: {csv_path}")
        if not os.path.exists(json_path):
            raise FileNotFoundError(f"Không tìm thấy file cấu hình Toy Instance: {json_path}")

        points_df = pd.read_csv(csv_path)
        with open(json_path, "r", encoding="utf-8") as f:
            instance_meta = json.load(f)

        feasible_witness = None
        if os.path.exists(witness_path):
            with open(witness_path, "r", encoding="utf-8") as f:
                feasible_witness = json.load(f)

        depot_id = int(instance_meta.get("depot_id", self.depot_index))
        fleet_k = int(instance_meta.get("fleet_k", 3))
        capacity_q = float(instance_meta.get("capacity_q", 200.0))
        dist_matrix_raw = np.asarray(instance_meta["distance_matrix"], dtype=float)

        # Kiểm định nghiêm ngặt qua preprocess_case_study_data
        prev_depot = self.depot_index
        self.depot_index = depot_id
        try:
            clean_df, clean_matrix = self.preprocess_case_study_data(
                points_df, dist_matrix_raw, capacity_q_max=capacity_q
            )
        finally:
            self.depot_index = prev_depot

        demands = {int(k): float(v) for k, v in instance_meta["demands"].items()}
        coordinates = {
            int(k): (float(v[0]), float(v[1])) for k, v in instance_meta.get("coordinates", {}).items()
        }
        customer_ids = [int(pid) for pid in clean_df["point_id"].tolist() if int(pid) != depot_id]

        return {
            "name": instance_meta.get("instance_name", "Toy_12_Points_CVRP"),
            "points_df": clean_df,
            "coordinates": coordinates,
            "distance_matrix": clean_matrix,
            "distance_matrix_m": clean_matrix,
            "distance_matrix_km": clean_matrix / 1000.0,
            "distance_unit": "m",
            "demands": demands,
            "customer_ids": customer_ids,
            "dimension": len(customer_ids),
            "num_points": len(clean_df),
            "fleet_k": fleet_k,
            "capacity_q_max": capacity_q,
            "depot_index": depot_id,
            "seed": instance_meta.get("seed", 42),
            "feasible_witness": feasible_witness,
            "points_file": csv_path,
            "instance_file": json_path,
            "witness_file": witness_path if feasible_witness is not None else None,
        }

    def load_cvrplib_instance(self, vrp_file_path: str) -> Dict[str, Any]:
        """
        Đọc và phân tích cú pháp file chuẩn CVRPLIB (.vrp) thông qua CVRPLIBLoader.
        """
        data = self.cvrp_loader.load_instance(vrp_file_path)
        name = data["name"]

        # Trích xuất số xe K quy ước từ tên chuẩn CVRPLIB (ví dụ E-n33-k4 -> K=4) nếu có
        fleet_k: Optional[int] = None
        m = re.search(r"-k(\d+)$", name, re.IGNORECASE)
        if m:
            fleet_k = int(m.group(1))

        sol_data = self.cvrp_loader.load_solution(vrp_file_path)
        if fleet_k is None and sol_data is not None and "routes" in sol_data:
            fleet_k = len(sol_data["routes"])

        customer_ids = [i for i in range(data["dimension"]) if i != data["depot"]]

        return {
            "name": name,
            "dimension": data["num_customers"],
            "num_points": data["dimension"],
            "fleet_k": fleet_k,
            "capacity_q_max": data["capacity"],
            "coords": data["node_coord"],
            "demands": data["demand"],
            "customer_ids": customer_ids,
            "distance_matrix": data["distance_matrix"],
            "distance_matrix_float": data.get("distance_matrix_float", data["distance_matrix"]),
            "distance_unit": "EUC_2D_int",
            "edge_weight_type": data.get("edge_weight_type", "EUC_2D"),
            "depot_index": data["depot"],
            "bks_solution": sol_data,
            "file_path": data.get("file_path"),
        }

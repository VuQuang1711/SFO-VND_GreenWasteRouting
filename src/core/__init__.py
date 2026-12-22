"""
Core Module cho bài toán Green VRP (Chuẩn hóa Step 3):
- DataLoader: Đọc và kiểm định dữ liệu nghiêm ngặt (Strict Validation, distance_unit tường minh).
- CVRPLIBLoader: Đọc benchmark quốc tế .vrp/.sol theo chuẩn TSPLIB EUC_2D nguyên (nint).
- RouteDecoder: Giải mã Random-Key, Greedy Split, 2D Fleet-Limited Split DP và Re-encoding.
- RouteValidator: Thẩm định 6 nhóm ràng buộc cứng (tách xe hoạt động và xe dự phòng [0, 0]).
- RouteEvaluator: Đánh giá 2 chế độ tách biệt (Benchmark CVRPLIB và Chi phí - CO2 ước tính cấp phường).
- GreedyNearestNeighbor: Thuật toán cơ sở tham lam có ràng buộc tải trọng và trần số xe K.
"""

from .data_loader import DataLoader
from .cvrplib_loader import CVRPLIBLoader
from .decoder import RouteDecoder
from .validator import RouteValidator
from .evaluator import RouteEvaluator
from .greedy_baseline import GreedyNearestNeighbor, BASELINE_BEFORE_NOTE

__all__ = [
    "DataLoader",
    "CVRPLIBLoader",
    "RouteDecoder",
    "RouteValidator",
    "RouteEvaluator",
    "GreedyNearestNeighbor",
    "BASELINE_BEFORE_NOTE",
]

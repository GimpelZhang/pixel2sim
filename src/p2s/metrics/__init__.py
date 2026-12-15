"""Phase 4 metrics package (P5)."""

from p2s.metrics.articulation import (aor, as_giou, axis_angle_error_rad,
                                      line_distance, match_joints,
                                      match_parts, rotation_geodesic_rad)
from p2s.metrics.closed import mesh_closure
from p2s.metrics.similarity import (MetricUnavailable, cosine_matrix,
                                    encode_images, encoder_notes,
                                    hungarian_match, mean_matched_similarity)

__all__ = [
    "MetricUnavailable", "aor", "as_giou", "axis_angle_error_rad",
    "cosine_matrix", "encode_images", "encoder_notes", "hungarian_match",
    "line_distance", "match_joints", "match_parts", "mean_matched_similarity",
    "mesh_closure", "rotation_geodesic_rad",
]

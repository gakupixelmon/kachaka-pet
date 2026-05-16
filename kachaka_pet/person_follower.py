"""
person_follower.py — 人検出・追従ノード

購読するトピック:
  /kachaka/object_detection/result  (kachaka_interfaces/msg/ObjectDetectionListStamped)
  /kachaka/lidar/scan               (sensor_msgs/msg/LaserScan)

配信するトピック:
  /kachaka_pet/person_detected   (std_msgs/msg/Bool)
  /kachaka_pet/person_angle      (std_msgs/msg/Float32)   ← 人の方位角 [rad]
  /kachaka_pet/person_distance   (std_msgs/msg/Float32)   ← 人までの距離 [m]

このノードは「検出情報の集約・配信」のみを担当します。
速度コマンドの発行は pet_node.py が行います。
単体で起動する場合は ros2 run kachaka_pet person_follower を使用。
"""

import math

import rclpy
from kachaka_interfaces.msg import ObjectDetection, ObjectDetectionListStamped
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool, Float32


class PersonFollowerNode(Node):
    """人の検出情報を集約してトピック配信するノード"""

    # ObjectDetection.label の定数
    LABEL_PERSON = 0  # Person detection label value

    # LiDAR: カチャカ正面方向の補正オフセット [rad]
    # カチャカの scan の angle_min は後方なので π/2 オフセットが必要
    LIDAR_FRONT_OFFSET = math.pi / 2

    def __init__(self) -> None:
        super().__init__("person_follower")

        # --- パラメータ宣言 ---
        self.declare_parameter("min_distance", 0.5)
        self.declare_parameter("max_distance", 1.2)

        # --- QoSプロファイルの設定 ---
        # カチャカのブリッジに合わせるため、Reliability を BEST_EFFORT に設定
        qos_profile = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10
        )

        # --- サブスクライバ ---
        self._detection_sub = self.create_subscription(
            ObjectDetectionListStamped,
            "/kachaka/object_detection/result",
            self._detection_callback,
            qos_profile,
        )
        self._lidar_sub = self.create_subscription(
            LaserScan,
            "/kachaka/lidar/scan",
            self._lidar_callback,
            qos_profile,
        )

        # --- パブリッシャ ---
        self._detected_pub = self.create_publisher(Bool, "/kachaka_pet/person_detected", 10)
        self._angle_pub = self.create_publisher(Float32, "/kachaka_pet/person_angle", 10)
        self._distance_pub = self.create_publisher(Float32, "/kachaka_pet/person_distance", 10)

        # --- 内部状態 ---
        self._person_detected = False
        self._person_angle = 0.0
        self._person_distance = 999.0

        # LiDAR からの最も近い障害物情報（人の距離推定に使う）
        self._lidar_closest_distance = 999.0
        self._lidar_closest_angle = 0.0

        # 10Hzで発行
        self._timer = self.create_timer(0.1, self._publish_state)

        self.get_logger().info("PersonFollowerNode 起動完了")

    # ------------------------------------------------------------------
    # コールバック
    # ------------------------------------------------------------------

    def _detection_callback(self, msg: ObjectDetectionListStamped) -> None:
        """
        物体検出結果を受け取る。
        最も score が高い PERSON を選択し、方位角を roi の中心から推定する。
        """
        persons = [d for d in msg.detection if d.label == self.LABEL_PERSON]

        if not persons:
            self._person_detected = False
            return

        self._person_detected = True

        # スコア最大の人を選択
        best = max(persons, key=lambda d: d.score)

        # roi の水平中心からの角度を推定（画像幅 640px を仮定）
        # roi.x_offset は左端ピクセル、roi.width はピクセル幅
        # 中心からのずれを正規化 → [-1, 1]
        IMAGE_WIDTH = 640
        roi_center_x = best.roi.x_offset + best.roi.width / 2
        normalized_x = (roi_center_x - IMAGE_WIDTH / 2) / (IMAGE_WIDTH / 2)

        # 水平視野角を70度と仮定 (Kachaka前面カメラの参考値)
        HFOV = math.radians(70)
        self._person_angle = normalized_x * (HFOV / 2)

        # 距離: detection メッセージの distance_median を優先使用
        if best.distance_median > 0.0:
            self._person_distance = best.distance_median
        else:
            # フォールバック: LiDAR の最近傍距離
            self._person_distance = self._lidar_closest_distance

        self.get_logger().debug(
            f"人検出: angle={self._person_angle:.2f} rad, "
            f"distance={self._person_distance:.2f} m, "
            f"score={best.score:.2f}"
        )

    def _lidar_callback(self, msg: LaserScan) -> None:
        """LiDAR スキャンから最近傍点を抽出する（距離推定のバックアップ）"""
        ranges = msg.ranges
        valid = [(r, i) for i, r in enumerate(ranges)
                 if msg.range_min < r < msg.range_max]

        if not valid:
            return

        min_range, min_idx = min(valid, key=lambda x: x[0])
        angle = msg.angle_min + min_idx * msg.angle_increment
        # カチャカ正面方向へのオフセット補正
        self._lidar_closest_angle = self._normalize_angle(angle + self.LIDAR_FRONT_OFFSET)
        self._lidar_closest_distance = min_range

    # ------------------------------------------------------------------
    # パブリッシュ
    # ------------------------------------------------------------------

    def _publish_state(self) -> None:
        """検出情報をトピックに発行する"""
        detected_msg = Bool()
        detected_msg.data = self._person_detected
        self._detected_pub.publish(detected_msg)

        angle_msg = Float32()
        angle_msg.data = float(self._person_angle)
        self._angle_pub.publish(angle_msg)

        distance_msg = Float32()
        distance_msg.data = float(self._person_distance)
        self._distance_pub.publish(distance_msg)

    # ------------------------------------------------------------------
    # ユーティリティ
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        """角度を [-π, π] に正規化する"""
        while angle > math.pi:
            angle -= 2 * math.pi
        while angle < -math.pi:
            angle += 2 * math.pi
        return angle


def main(args=None):
    rclpy.init(args=args)
    node = PersonFollowerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

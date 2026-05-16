"""
camera_viewer.py — カメラ映像と人検出結果をウィンドウ表示するノード

購読するトピック:
  /kachaka/front_camera/image_raw      (sensor_msgs/msg/Image)
  /kachaka/object_detection/result     (kachaka_interfaces/msg/ObjectDetectionListStamped)

実行方法 (※コンテナ内ではなく、X11等のGUIが表示できる環境が必要です):
  ros2 run kachaka_pet camera_viewer
"""

import cv2
import rclpy
from cv_bridge import CvBridge
from kachaka_interfaces.msg import ObjectDetection, ObjectDetectionListStamped
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image


class CameraViewerNode(Node):
    def __init__(self) -> None:
        super().__init__("camera_viewer")
        
        self._bridge = CvBridge()
        
        # カチャカのブリッジに合わせたQoS
        qos_profile = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10
        )

        # 最新の画像と検出結果を保持する変数
        self._latest_image = None
        self._latest_detections = []

        # --- サブスクライバ ---
        self.create_subscription(
            Image,
            "/kachaka/front_camera/image_raw",
            self._image_callback,
            qos_profile
        )
        
        self.create_subscription(
            ObjectDetectionListStamped,
            "/kachaka/object_detection/result",
            self._detection_callback,
            qos_profile
        )

        # 描画用のタイマー (約20fps)
        self.create_timer(0.05, self._draw_loop)
        
        self.get_logger().info("CameraViewerNode 起動完了。カメラウィンドウを表示します...")

    def _image_callback(self, msg: Image) -> None:
        """カメラ画像を受信し、OpenCV形式に変換して保持"""
        try:
            self._latest_image = self._bridge.imgmsg_to_cv2(msg, "bgr8")
        except Exception as e:
            self.get_logger().warn(f"画像変換エラー: {e}")

    def _detection_callback(self, msg: ObjectDetectionListStamped) -> None:
        """検出結果を受信して保持"""
        self._latest_detections = msg.detection

    def _draw_loop(self) -> None:
        """保持している画像と検出結果を合成してウィンドウ表示"""
        if self._latest_image is None:
            return

        # 描画用にコピーを作成
        img = self._latest_image.copy()

        # 検出結果の描画
        for det in self._latest_detections:
            if det.label == ObjectDetection.PERSON:
                roi = det.roi
                x = roi.x_offset
                y = roi.y_offset
                w = roi.width
                h = roi.height
                
                # 人の周りに緑の枠を描画
                cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 2)
                
                # スコア（確信度）と距離をテキストで表示
                distance = det.distance_median
                text = f"Person: {det.score:.2f} (Dist: {distance:.2f}m)"
                cv2.putText(
                    img, text, (x, max(15, y - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2
                )

        # OpenCVでウィンドウ表示
        cv2.imshow("Kachaka Front Camera - Person Detection", img)
        cv2.waitKey(1)

    def destroy_node(self) -> None:
        cv2.destroyAllWindows()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = CameraViewerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

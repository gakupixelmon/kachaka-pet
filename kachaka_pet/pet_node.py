"""
pet_node.py — カチャカペット メインノード（統合制御）

このノードが全てを統合し、カチャカを「ペット」として動作させます。

購読するトピック:
  /kachaka_pet/person_detected   (std_msgs/msg/Bool)
  /kachaka_pet/person_angle      (std_msgs/msg/Float32)
  /kachaka_pet/person_distance   (std_msgs/msg/Float32)
  /kachaka_pet/voice_command     (std_msgs/msg/String)

配信するトピック:
  /kachaka/manual_control/cmd_vel  (geometry_msgs/msg/Twist)   ← 速度制御
  /kachaka_pet/current_state       (std_msgs/msg/String)        ← 現在の状態
  /kachaka_pet/speak_text          (std_msgs/msg/String)        ← 発話テキスト

アクションクライアント:
  /kachaka/kachaka_command/execute  (kachaka_interfaces/action/ExecKachakaCommand)
  ← Kachakaへの音声合成コマンド送信に使用

起動方法:
  ros2 run kachaka_pet pet_node

すべてを一緒に起動する場合（推奨）:
  ros2 run kachaka_pet pet_node &
  ros2 run kachaka_pet person_follower &
  ros2 run kachaka_pet voice_command
"""

import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import Bool, Float32, String

from .pet_behavior import PetBehavior, PetState

# kachaka_interfaces は optional（未インストール時もデモ動作可能）
try:
    from kachaka_interfaces.action import ExecKachakaCommand
    from kachaka_interfaces.msg import KachakaCommand
    from rclpy.action import ActionClient
    KACHAKA_INTERFACES_AVAILABLE = True
except ImportError:
    KACHAKA_INTERFACES_AVAILABLE = False


class KachakaPetNode(Node):
    """カチャカペット統合制御ノード"""

    # ペットの「声」— 状態変化時にカチャカに喋らせるセリフ
    SPEECH_MAP = {
        PetState.GREETING: "わーい！人間さんを見つけたよ！",
        PetState.IDLE: "どこいったのかな…",
        PetState.STOPPED_BY_VOICE: "わかった！止まるね！",
        PetState.FOLLOWING: "",   # 追従中は喋らない
        PetState.TURNING: "",
        PetState.EMERGENCY_STOP: "緊急停止します！",
    }

    # 同じセリフを繰り返す最低間隔 [s]
    MIN_SPEECH_INTERVAL = 5.0

    # 制御周期 [s]
    CONTROL_PERIOD = 0.1

    def __init__(self) -> None:
        super().__init__("kachaka_pet")

        # --- パラメータ ---
        self.declare_parameter("enable_speech", True)    # 発話機能ON/OFF
        self.declare_parameter("max_linear_speed", 0.3)  # 最大前進速度 [m/s]
        self.declare_parameter("max_angular_speed", 1.0) # 最大回転速度 [rad/s]

        enable_speech = self.get_parameter("enable_speech").get_parameter_value().bool_value
        max_lin = self.get_parameter("max_linear_speed").get_parameter_value().double_value
        max_ang = self.get_parameter("max_angular_speed").get_parameter_value().double_value

        # --- ペット行動ステートマシン ---
        self._behavior = PetBehavior(logger=self.get_logger())
        self._behavior.LINEAR_SPEED = min(PetBehavior.LINEAR_SPEED, max_lin)
        self._behavior.ANGULAR_SPEED = min(PetBehavior.ANGULAR_SPEED, max_ang)

        # --- サブスクライバ（person_follower ノードからの検出情報） ---
        self._detected_sub = self.create_subscription(
            Bool, "/kachaka_pet/person_detected", self._detected_callback, 10
        )
        self._angle_sub = self.create_subscription(
            Float32, "/kachaka_pet/person_angle", self._angle_callback, 10
        )
        self._distance_sub = self.create_subscription(
            Float32, "/kachaka_pet/person_distance", self._distance_callback, 10
        )
        # voice_command ノードからのコマンド
        self._voice_sub = self.create_subscription(
            String, "/kachaka_pet/voice_command", self._voice_callback, 10
        )

        # --- パブリッシャ ---
        self._cmd_vel_pub = self.create_publisher(
            Twist, "/kachaka/manual_control/cmd_vel", 10
        )
        self._state_pub = self.create_publisher(
            String, "/kachaka_pet/current_state", 10
        )
        self._speak_pub = self.create_publisher(
            String, "/kachaka_pet/speak_text", 10
        )

        # --- アクションクライアント（カチャカ音声合成） ---
        self._action_client = None
        self._enable_speech = enable_speech
        if enable_speech and KACHAKA_INTERFACES_AVAILABLE:
            self._action_client = ActionClient(
                self,
                ExecKachakaCommand,
                "/kachaka/kachaka_command/execute",
            )
            self.get_logger().info("カチャカ音声合成アクションクライアント初期化中...")
        elif not KACHAKA_INTERFACES_AVAILABLE:
            self.get_logger().warn(
                "kachaka_interfaces が見つかりません。発話機能は無効です。"
            )

        # --- 内部状態 ---
        self._prev_state = PetState.IDLE
        self._last_speech_time: dict[PetState, float] = {}
        self._last_update_time = time.time()

        # --- 制御タイマー ---
        self._timer = self.create_timer(self.CONTROL_PERIOD, self._control_loop)

        self.get_logger().info(
            "🐾 KachakaPetNode 起動完了！\n"
            "  人を見せると自動で追いかけます。\n"
            "  「止まれ」「来い」などで音声制御できます。\n"
            f"  音声合成: {'有効' if enable_speech else '無効'}"
        )

    # ------------------------------------------------------------------
    # サブスクライバコールバック
    # ------------------------------------------------------------------

    def _detected_callback(self, msg: Bool) -> None:
        self._behavior.person_detected = msg.data

    def _angle_callback(self, msg: Float32) -> None:
        self._behavior.person_angle = msg.data

    def _distance_callback(self, msg: Float32) -> None:
        self._behavior.person_distance = msg.data

    def _voice_callback(self, msg: String) -> None:
        self.get_logger().info(f"音声コマンド受信: '{msg.data}'")
        self._behavior.set_voice_command(msg.data)

    # ------------------------------------------------------------------
    # メイン制御ループ
    # ------------------------------------------------------------------

    def _control_loop(self) -> None:
        """CONTROL_PERIOD ごとに呼ばれるメインループ"""
        now = time.time()
        dt = now - self._last_update_time
        self._last_update_time = now

        # ステートマシンを更新して速度コマンドを取得
        linear_x, angular_z = self._behavior.update(dt)

        # 速度コマンドをカチャカに送信
        twist = Twist()
        twist.linear.x = linear_x
        twist.angular.z = angular_z
        self._cmd_vel_pub.publish(twist)

        # 現在の状態をトピックに発行
        current_state = self._behavior.state
        state_msg = String()
        state_msg.data = current_state.name
        self._state_pub.publish(state_msg)

        # 状態が変化した場合は発話
        if current_state != self._prev_state:
            self._on_state_changed(self._prev_state, current_state)
            self._prev_state = current_state

    # ------------------------------------------------------------------
    # 状態変化ハンドラ
    # ------------------------------------------------------------------

    def _on_state_changed(self, prev: PetState, curr: PetState) -> None:
        """状態遷移時の処理（ログ + 発話）"""
        self.get_logger().info(
            f"状態遷移: {prev.name} → {curr.name}"
        )

        text = self.SPEECH_MAP.get(curr, "")
        if not text:
            return

        # 同じセリフの連続発話を抑制
        last_time = self._last_speech_time.get(curr, 0.0)
        if time.time() - last_time < self.MIN_SPEECH_INTERVAL:
            return

        self._last_speech_time[curr] = time.time()
        self._speak(text)

    def _speak(self, text: str) -> None:
        """カチャカに発話させる"""
        # トピックにも発行（他ノードが使えるように）
        msg = String()
        msg.data = text
        self._speak_pub.publish(msg)

        self.get_logger().info(f"カチャカ発話: '{text}'")

        # カチャカ本体の TTS を使う（アクションクライアント経由）
        if self._action_client is None or not KACHAKA_INTERFACES_AVAILABLE:
            return

        try:
            command = KachakaCommand()
            command.command_type = KachakaCommand.SPEAK_COMMAND
            command.speak_command_text = text

            goal_msg = ExecKachakaCommand.Goal()
            goal_msg.kachaka_command = command

            self._action_client.send_goal_async(goal_msg)
        except Exception as e:
            self.get_logger().warn(f"発話コマンド送信エラー: {e}")


def main(args=None):
    rclpy.init(args=args)
    node = KachakaPetNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        # 停止コマンドを送信してから終了
        try:
            pub = node.create_publisher(Twist, "/kachaka/manual_control/cmd_vel", 10)
            pub.publish(Twist())
        except Exception:
            pass
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

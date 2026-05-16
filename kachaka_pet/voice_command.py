"""
voice_command.py — 音声コマンド検知ノード

マイクからの音声をリアルタイムで認識し、コマンドキーワードを検出します。
音声認識には SpeechRecognition + Google Speech API (無料版) を使用します。

配信するトピック:
  /kachaka_pet/voice_command  (std_msgs/msg/String)  ← 認識されたコマンド文字列

対応コマンド（日本語・英語）:
  停止  : "止まれ", "とまれ", "stop", "お座り", "おすわり", "sit"
  追従  : "来い", "こい", "おいで", "come", "follow"
  挨拶  : "こんにちは", "hello", "hi", "やあ"

依存ライブラリのインストール:
  pip install SpeechRecognition pyaudio

注意:
  * インターネット接続が必要です（Google STT API を使用）
  * マイクデバイスが必要です
  * オフライン認識が必要な場合は vosk や whisper への差し替えを推奨
"""

import threading

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

# SpeechRecognitionのインポートを試みる
try:
    import speech_recognition as sr
    SPEECH_RECOGNITION_AVAILABLE = True
except ImportError:
    SPEECH_RECOGNITION_AVAILABLE = False


# 認識対象のコマンドキーワード（日本語・英語）
COMMAND_KEYWORDS = {
    # 停止系
    "止まれ", "とまれ", "止まり", "stop", "お座り", "おすわり", "sit",
    # 追従系
    "来い", "こい", "おいで", "come", "follow",
    # 挨拶系
    "こんにちは", "hello", "hi", "やあ",
}


class VoiceCommandNode(Node):
    """音声コマンドを検知してトピック配信するノード"""

    def __init__(self) -> None:
        super().__init__("voice_command")

        # --- パラメータ ---
        self.declare_parameter("language", "ja-JP")          # 認識言語
        self.declare_parameter("energy_threshold", 300)      # マイク感度
        self.declare_parameter("pause_threshold", 0.8)       # 発話間の無音判定 [s]
        self.declare_parameter("phrase_time_limit", 5.0)     # 1発話の最大長さ [s]

        lang = self.get_parameter("language").get_parameter_value().string_value
        energy = self.get_parameter("energy_threshold").get_parameter_value().integer_value
        pause = self.get_parameter("pause_threshold").get_parameter_value().double_value
        phrase_limit = self.get_parameter("phrase_time_limit").get_parameter_value().double_value

        # --- パブリッシャ ---
        self._pub = self.create_publisher(String, "/kachaka_pet/voice_command", 10)

        if not SPEECH_RECOGNITION_AVAILABLE:
            self.get_logger().warn(
                "SpeechRecognition ライブラリが見つかりません。\n"
                "  pip install SpeechRecognition pyaudio\n"
                "  でインストール後、再起動してください。\n"
                "  デバッグ用にトピックの手動送信は可能です。"
            )
            return

        # --- 音声認識エンジン初期化 ---
        self._recognizer = sr.Recognizer()
        self._recognizer.energy_threshold = energy
        self._recognizer.pause_threshold = pause
        self._recognizer.phrase_time_limit = phrase_limit

        try:
            self._microphone = sr.Microphone()
        except OSError as e:
            self.get_logger().error(f"マイクの初期化に失敗しました: {e}")
            return

        self._language = lang
        self._running = True

        # バックグラウンドスレッドで音声認識を実行
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

        self.get_logger().info(
            f"VoiceCommandNode 起動完了 (言語: {lang}, 感度: {energy})"
        )

    # ------------------------------------------------------------------
    # 音声認識ループ
    # ------------------------------------------------------------------

    def _listen_loop(self) -> None:
        """バックグラウンドスレッドで継続的に音声を認識する"""
        self.get_logger().info("マイク待機中... 話しかけてください。")

        with self._microphone as source:
            # 環境ノイズに適応
            self.get_logger().info("環境ノイズを調整中 (2秒)...")
            self._recognizer.adjust_for_ambient_noise(source, duration=2)
            self.get_logger().info(
                f"準備完了。エネルギー閾値: {self._recognizer.energy_threshold:.0f}"
            )

            while self._running and rclpy.ok():
                try:
                    audio = self._recognizer.listen(
                        source,
                        timeout=3.0,
                        phrase_time_limit=5.0,
                    )
                    self._recognize_and_publish(audio)
                except sr.WaitTimeoutError:
                    # タイムアウトは正常（無音状態）
                    continue
                except Exception as e:
                    self.get_logger().warn(f"リスニングエラー: {e}")

    def _recognize_and_publish(self, audio) -> None:
        """音声を認識し、コマンドが含まれていればトピックに発行する"""
        try:
            text = self._recognizer.recognize_google(audio, language=self._language)
            self.get_logger().info(f"音声認識結果: '{text}'")

            # コマンドキーワードを検索
            matched_commands = [kw for kw in COMMAND_KEYWORDS if kw in text]

            if matched_commands:
                # 最初にマッチしたコマンドを配信（複数マッチの場合）
                command = text  # テキスト全体を渡してPetBehaviorに解釈させる
                msg = String()
                msg.data = command
                self._pub.publish(msg)
                self.get_logger().info(
                    f"コマンド発行: '{command}' "
                    f"(マッチキーワード: {matched_commands})"
                )
            else:
                self.get_logger().debug(f"コマンドなし: '{text}'")

        except sr.UnknownValueError:
            self.get_logger().debug("音声を認識できませんでした")
        except sr.RequestError as e:
            self.get_logger().warn(f"Google STT APIエラー: {e}")

    # ------------------------------------------------------------------
    # ライフサイクル
    # ------------------------------------------------------------------

    def destroy_node(self) -> None:
        self._running = False
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = VoiceCommandNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

"""
pet_behavior.py — カチャカペットのステートマシン

ペットの内部状態を管理します。

状態遷移:
  IDLE  ←→  FOLLOWING   (人を検出 / 見失う)
  IDLE  ←→  VOICE_WAIT  (音声コマンド受信中)
  FOLLOWING ←→ TURNING  (人の方向に向き直す)
  どの状態からでも EMERGENCY_STOP へ遷移可能
"""

from enum import Enum, auto


class PetState(Enum):
    """ペットの動作状態"""
    IDLE = auto()           # 待機中（人が見えない）
    FOLLOWING = auto()      # 人を追従中（前進）
    TURNING = auto()        # 人の方向へ向き直し中
    STOPPED_BY_VOICE = auto()  # 音声コマンドで停止中
    GREETING = auto()       # 人を発見した直後の挨拶中
    EMERGENCY_STOP = auto() # 緊急停止


class PetBehavior:
    """
    ペット行動ステートマシン

    遷移ルール
    ----------
    * 人を検出 & 状態が IDLE / GREETING でない → GREETING → FOLLOWING
    * 人が画面中央からずれている → TURNING
    * 人が消えた → IDLE
    * 音声コマンド "止まれ" / "stop" → STOPPED_BY_VOICE
    * 音声コマンド "来い" / "come" → FOLLOWING (強制)
    * 音声コマンド "お座り" / "sit" → STOPPED_BY_VOICE
    * 人が近すぎる (< MIN_DISTANCE) → 停止 (前進のみキャンセル)
    * 人が十分離れている (> MAX_DISTANCE) → 前進
    """

    # 距離しきい値 [m]
    MIN_DISTANCE = 0.5   # これより近ければ前進しない
    MAX_DISTANCE = 1.2   # これより遠ければ前進する

    # 角度しきい値 [rad]
    ANGULAR_THRESHOLD = 0.25  # これより小さければ正面を向いていると判定
    ANGULAR_TOLERANCE = 0.8   # これより大きければ大きく方向転換

    # 速度設定
    LINEAR_SPEED = 0.25   # 前進速度 [m/s]
    ANGULAR_SPEED = 0.8   # 回転速度 [rad/s]

    # 挨拶の継続時間 [s]
    GREETING_DURATION = 2.0

    def __init__(self, logger=None):
        self.state = PetState.IDLE
        self._logger = logger
        self._greeting_timer = 0.0

        # 外部から更新されるセンサ情報
        self.person_detected = False
        self.person_angle = 0.0        # 人の方位角 [rad]
        self.person_distance = 999.0   # 人までの距離 [m]
        self.voice_command = None      # 最新の音声コマンド文字列

        # コマンド停止フラグ（明示的に解除されるまで持続）
        self._command_stop = False

    # ------------------------------------------------------------------
    # 外部から呼び出す更新メソッド
    # ------------------------------------------------------------------

    def update(self, dt: float) -> tuple:
        """
        状態を更新し、(linear_x, angular_z) を返す。

        Parameters
        ----------
        dt : float
            前回の呼び出しからの経過時間 [s]

        Returns
        -------
        (linear_x, angular_z) : tuple[float, float]
        """
        self._process_voice_command()
        self._update_state(dt)
        cmd = self._compute_velocity()
        self._log_state()
        # 音声コマンドは処理済みにする
        self.voice_command = None
        return cmd

    def set_voice_command(self, command: str):
        """音声コマンドをセットする（コールバックから呼び出し）"""
        self.voice_command = command

    # ------------------------------------------------------------------
    # 内部ロジック
    # ------------------------------------------------------------------

    def _process_voice_command(self):
        """音声コマンドを解釈して状態を変更する"""
        if self.voice_command is None:
            return

        cmd = self.voice_command.lower()
        self._log(f"音声コマンド受信: '{cmd}'")

        # 停止コマンド
        if any(kw in cmd for kw in ["止まれ", "とまれ", "stop", "sit", "お座り", "おすわり"]):
            self._command_stop = True
            self.state = PetState.STOPPED_BY_VOICE
            self._log("コマンド: 停止")

        # 追従再開コマンド
        elif any(kw in cmd for kw in ["来い", "こい", "おいで", "come", "follow"]):
            self._command_stop = False
            if self.person_detected:
                self.state = PetState.FOLLOWING
            else:
                self.state = PetState.IDLE
            self._log("コマンド: 追従再開")

        # 挨拶コマンド
        elif any(kw in cmd for kw in ["hello", "こんにちは", "やあ", "hi"]):
            self._log("コマンド: 挨拶（返答のみ）")

    def _update_state(self, dt: float):
        """センサ情報を元に状態遷移を実行"""
        if self.state == PetState.EMERGENCY_STOP:
            return  # 緊急停止は外部から解除されるまで維持

        if self.state == PetState.STOPPED_BY_VOICE:
            # コマンド停止中は人が消えてもそのまま
            return

        if self.state == PetState.GREETING:
            self._greeting_timer -= dt
            if self._greeting_timer <= 0:
                self.state = PetState.FOLLOWING
            return

        if not self.person_detected:
            self.state = PetState.IDLE
            return

        # 人を検出している
        if self.state == PetState.IDLE:
            # 新たに人を発見
            self.state = PetState.GREETING
            self._greeting_timer = self.GREETING_DURATION
            return

        # 角度ずれが大きければ向き直し
        if abs(self.person_angle) > self.ANGULAR_THRESHOLD:
            self.state = PetState.TURNING
        else:
            self.state = PetState.FOLLOWING

    def _compute_velocity(self) -> tuple:
        """現在の状態から速度コマンドを計算する"""
        if self.state in (PetState.IDLE, PetState.GREETING,
                          PetState.STOPPED_BY_VOICE, PetState.EMERGENCY_STOP):
            return (0.0, 0.0)

        if self.state == PetState.TURNING:
            # 人の方向に回転（左右に応じて符号を変える）
            ang = -self.ANGULAR_SPEED if self.person_angle > 0 else self.ANGULAR_SPEED
            return (0.0, ang)

        if self.state == PetState.FOLLOWING:
            if self.person_distance < self.MIN_DISTANCE:
                # 近すぎる → その場で向き直しのみ
                ang = -self.ANGULAR_SPEED if self.person_angle > 0 else self.ANGULAR_SPEED
                return (0.0, ang if abs(self.person_angle) > self.ANGULAR_THRESHOLD else 0.0)
            # 十分距離があれば前進
            return (self.LINEAR_SPEED, 0.0)

        return (0.0, 0.0)

    def _log(self, msg: str):
        if self._logger:
            self._logger.info(f"[PetBehavior] {msg}")

    def _log_state(self):
        if self._logger:
            self._logger.info(
                f"[State] {self.state.name} | "
                f"person={self.person_detected} | "
                f"dist={self.person_distance:.2f}m | "
                f"angle={self.person_angle:.2f}rad"
            )

# 🐾 kachaka_pet — カチャカをペットにするROS2パッケージ

カチャカが**人を検出して自動で追いかけ**、**音声コマンドで制御**できるペットロボットになるパッケージです。

---

## システム構成図

```
        ┌─────────────────────────────────────────────────────┐
        │                   カチャカ本体                         │
        │  /kachaka/object_detection/result  (物体検出)         │
        │  /kachaka/lidar/scan               (LiDAR)           │
        │  /kachaka/manual_control/cmd_vel   (速度指令)         │
        │  /kachaka/kachaka_command/execute  (Action: TTS等)   │
        └────────────────┬────────────────────────────────────┘
                         │ ROS2ブリッジ (Docker)
     ┌───────────────────▼──────────────────┐
     │         kachaka_pet パッケージ         │
     │                                      │
     │  ┌─────────────────┐                 │
     │  │ person_follower │ 人検出・位置推定  │
     │  └────────┬────────┘                 │
     │           │ /kachaka_pet/person_*    │
     │  ┌────────▼────────┐                 │
     │  │   pet_node      │ ← 統合制御      │
     │  │ (PetBehavior)   │                 │
     │  └────────┬────────┘                 │
     │           │ /kachaka_pet/voice_cmd   │
     │  ┌────────▼────────┐                 │
     │  │ voice_command   │ 音声コマンド認識  │
     │  └─────────────────┘                 │
     └──────────────────────────────────────┘
```

---

## 前提条件

1. **ROS2 Humble** がインストール済み
2. **kachaka-api** の ROS2ブリッジが起動済み
   ```bash
   cd ~/kachaka-api/tools/ros2_bridge
   ./start_bridge.sh <カチャカのIPアドレス>
   ```
3. **kachaka_interfaces** がビルド済み

---

## セットアップ

### 1. 仮想環境の構築と依存ライブラリのインストール

macOSのシステム環境を汚さないよう、仮想環境（venv）の使用を推奨します。

```bash
cd ~/ros2_humble_ws

# 仮想環境の作成
python3 -m venv venv
# 仮想環境の有効化
source venv/bin/activate

# macOS依存ライブラリのインストール（brew）
brew install portaudio

# Pythonライブラリのインストール
pip install --upgrade pip
pip install SpeechRecognition pyaudio
```

### 2. パッケージのビルド

ビルドの際は、ROS2環境と仮想環境の両方を `source` してください。

```bash
cd ~/ros2_humble_ws
source /opt/ros/humble/setup.bash
source venv/bin/activate

colcon build --packages-select kachaka_pet
source install/setup.bash
```

---

## 起動方法

### 方法A：全ノードを個別ターミナルで起動

```bash
# ターミナル1: 人検出・追従ノード
ros2 run kachaka_pet person_follower

# ターミナル2: 音声コマンドノード
ros2 run kachaka_pet voice_command

# ターミナル3: ペット制御メインノード
ros2 run kachaka_pet pet_node
```

### 方法B：1コマンドで全部起動（推奨）

```bash
ros2 run kachaka_pet person_follower & \
ros2 run kachaka_pet voice_command & \
ros2 run kachaka_pet pet_node
```

---

## 音声コマンド一覧

| コマンド | 発話例 | 動作 |
|---------|--------|------|
| 停止 | 「止まれ」「止まって」「stop」「お座り」「sit」 | 追従を停止 |
| 追従再開 | 「来い」「おいで」「come」「follow」 | 追従を再開 |
| 挨拶 | 「こんにちは」「hello」「hi」 | ログ出力のみ |

---

## ペットの行動状態

```
IDLE  ────────── 人を検出 ──────────► GREETING (2秒挨拶)
  ▲                                         │
  │                                         ▼
  └── 人が消えた ────────────────── FOLLOWING (追従)
                                            │
                      人がずれている ──► TURNING (向き直し)
                                            │
                      音声「止まれ」 ──► STOPPED_BY_VOICE
                      音声「来い」   ──► FOLLOWING
```

---

## トピック一覧

### 購読（Subscribe）
| トピック名 | 型 | 説明 |
|-----------|-----|------|
| `/kachaka/object_detection/result` | `ObjectDetectionListStamped` | カチャカ物体検出 |
| `/kachaka/lidar/scan` | `LaserScan` | LiDARスキャン |
| `/kachaka_pet/person_detected` | `Bool` | 人検出フラグ |
| `/kachaka_pet/person_angle` | `Float32` | 人の方位角 [rad] |
| `/kachaka_pet/person_distance` | `Float32` | 人までの距離 [m] |
| `/kachaka_pet/voice_command` | `String` | 音声コマンド |

### 配信（Publish）
| トピック名 | 型 | 説明 |
|-----------|-----|------|
| `/kachaka/manual_control/cmd_vel` | `Twist` | カチャカへの速度指令 |
| `/kachaka_pet/current_state` | `String` | 現在のペット状態 |
| `/kachaka_pet/speak_text` | `String` | カチャカが発話するテキスト |

---

## パラメータ

### pet_node
| パラメータ名 | デフォルト | 説明 |
|------------|---------|------|
| `enable_speech` | `true` | カチャカ音声合成の有効/無効 |
| `max_linear_speed` | `0.3` | 最大前進速度 [m/s] |
| `max_angular_speed` | `1.0` | 最大回転速度 [rad/s] |

```bash
ros2 run kachaka_pet pet_node --ros-args -p max_linear_speed:=0.2
```

### voice_command
| パラメータ名 | デフォルト | 説明 |
|------------|---------|------|
| `language` | `ja-JP` | 音声認識言語 |
| `energy_threshold` | `300` | マイク感度（大きいほど感度低） |
| `pause_threshold` | `0.8` | 発話間の無音判定時間 [s] |

---

## デバッグ用コマンド

```bash
# 現在の状態を確認
ros2 topic echo /kachaka_pet/current_state

# 人が検出されているか確認
ros2 topic echo /kachaka_pet/person_detected

# 音声コマンドを手動でテスト（マイクなしでも動作確認可能）
ros2 topic pub /kachaka_pet/voice_command std_msgs/msg/String "data: '止まれ'"
ros2 topic pub /kachaka_pet/voice_command std_msgs/msg/String "data: '来い'"

# 速度コマンドの確認
ros2 topic echo /kachaka/manual_control/cmd_vel
```

---

## カスタマイズ例

### 追従距離の変更
`pet_behavior.py` の定数を変更:
```python
MIN_DISTANCE = 0.5   # 近づきすぎない距離 [m]
MAX_DISTANCE = 1.2   # この距離以上なら前進 [m]
```

### 発話セリフの変更
`pet_node.py` の `SPEECH_MAP` を編集:
```python
SPEECH_MAP = {
    PetState.GREETING: "やあ！一緒に遊ぼう！",
    PetState.IDLE: "寂しいな…",
    ...
}
```

### オフライン音声認識（Vosk）への切り替え
`voice_command.py` の `recognize_google` を `recognize_vosk` に変更し、
日本語モデル（`vosk-model-ja-0.22`）をダウンロードして使用します。

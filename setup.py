from setuptools import find_packages, setup

package_name = 'kachaka_pet'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools', 'kachaka_interfaces'],
    zip_safe=True,
    maintainer='User',
    maintainer_email='user@example.com',
    description='カチャカをペットにするROS2パッケージ',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            # メインのペットノード（統合制御）
            'pet_node = kachaka_pet.pet_node:main',
            # 人追従のみ単体で起動する場合
            'person_follower = kachaka_pet.person_follower:main',
            # 音声コマンドのみ単体で起動する場合
            'voice_command = kachaka_pet.voice_command:main',
            # カメラビューアー
            'camera_viewer = kachaka_pet.camera_viewer:main',
        ],
    },
)

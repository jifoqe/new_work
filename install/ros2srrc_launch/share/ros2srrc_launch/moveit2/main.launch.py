#!/usr/bin/env python3
import os
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, TimerAction, RegisterEventHandler
from launch_ros.actions import Node
from launch.launch_description_sources import PythonLaunchDescriptionSource
from ament_index_python.packages import get_package_share_directory
from launch.substitutions import Command, FindExecutable, PathJoinSubstitution
from launch.event_handlers import OnProcessExit
from launch_ros.substitutions import FindPackageShare
from moveit_configs_utils import MoveItConfigsBuilder

def generate_launch_description():
    # 1. 基本路徑設定
    moveit_config_pkg = "tm5-700_moveit_config"
    gazebo_pkg = "tm_gazebo" # 請根據你實際的 gazebo 資源包路徑修改

    # 2. 使用 MoveItConfigsBuilder 讀取所有配置 (這會自動處理 SRDF/Joint Limits/Kinematics)
    moveit_config = (
        MoveItConfigsBuilder("tm5-700", package_name=moveit_config_pkg)
        .robot_description(file_path="config/tm5-700.urdf.xacro") # 確保路徑正確
        .robot_description_semantic(file_path="config/tm5-700_gz.srdf")
        .planning_pipelines(pipelines=["pilz_industrial_motion_planner"])
        .to_moveit_configs()
    )

    # 3. Gazebo Launch
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(get_package_share_directory('gazebo_ros'), 'launch', 'gazebo.launch.py')
        ),
    )

    # 4. Robot State Publisher (使用 moveit_config 產生的 robot_description)
    rsp_node = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        output='both',
        parameters=[moveit_config.robot_description, {'use_sim_time': True}]
    )

    # 5. Spawn Entity (將機器人放入 Gazebo)
    spawn_tm5 = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        arguments=[
            '-entity', 'tm5_700',
            '-topic', 'robot_description',
            '-x', '0.0', '-y', '0.0', '-z', '0.1'
        ],
        output='screen'
    )

    # 6. Static TF (world -> base_link)
    static_tf = Node(
        package="tf2_ros",
        executable="static_transform_publisher",
        arguments=["0", "0", "0", "0", "0", "0", "world", "base_link"]
    )

    # 7. 控制器 Spawners (由 Gazebo 的插件啟動後執行)
    jsb_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["joint_state_broadcaster"]
    )

    arm_controller_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["tmr_arm_controller"] # 請確保名稱與 ros2_controllers.yaml 一致
    )

    # 8. Move Group 節點
    run_move_group_node = Node(
        package="moveit_ros_move_group",
        executable="move_group",
        output="screen",
        parameters=[
            moveit_config.to_dict(),
            {"use_sim_time": True},
        ],
    )

    # 9. RViz
    rviz_base = os.path.join(get_package_share_directory(moveit_config_pkg), "rviz")
    rviz_node = Node(
        package="rviz2",
        executable="rviz2",
        arguments=["-d", os.path.join(rviz_base, "moveit.rviz")],
        parameters=[
            moveit_config.robot_description,
            moveit_config.robot_description_semantic,
            moveit_config.planning_pipelines,
            moveit_config.robot_description_kinematics,
            {"use_sim_time": True},
        ],
    )

    # ==================== 事件處理與啟動順序 ====================
    # A. 等到機器人生成後，再啟動控制器
    load_controllers = RegisterEventHandler(
        OnProcessExit(
            target_action=spawn_tm5,
            on_exit=[jsb_spawner, arm_controller_spawner]
        )
    )

    # B. 等到控制器啟動後，延遲一下再啟動 MoveIt
    start_moveit = RegisterEventHandler(
        OnProcessExit(
            target_action=arm_controller_spawner,
            on_exit=[
                TimerAction(
                    period=3.0,
                    actions=[rviz_node, run_move_group_node]
                )
            ]
        )
    )

    return LaunchDescription([
        gazebo,
        rsp_node,
        spawn_tm5,
        static_tf,
        load_controllers,
        start_moveit
    ])
# A Task-Space Imitation Learning System for Robotic Meal-Prepping

Code, data, and videos for the paper *A Task-Space Imitation Learning System for Robotic Meal-Prepping*,
Taeuk Sun, Baekseok Kim, Ariz Jahangir, and Paul Oh, IEEE CCWC 2027 (to appear).

**[Videos of all trials](https://youtube.com/playlist?list=PLEF47b03Z0MA)** ·
**[Dataset](https://huggingface.co/datasets/sunuk000/rb5-lunchbox-packing)** ·
**[Policy](https://huggingface.co/sunuk000/act-rb5-lunchbox-packing)** ·
**[Citation](#citation)**

A Rainbow Robotics RB5-850 learns to pack a lunchbox from demonstrations given with a kinematically different
leader arm (RB-Y1, seven joints). The policy puts a model carrot into a black box, then an Oreo into the large
hole and a RITZ into the small hole of a meal box, in that order, from three RGB cameras.


https://github.com/user-attachments/assets/425b3098-4494-44a5-b52f-3b8b0602c27f


*Autonomous runs at 2x speed: a successful trial; missed grasps of the carrot and the Oreo, each followed by a
re-grasp and placement; and a failure in which the fingertips flick the carrot away.*

**Full evaluation videos:** the [playlist](https://youtube.com/playlist?list=PLEF47b03Z0MA) has every trial of
both evaluated policies, in order, each from its start key, at 2x speed. The 30 trials of the main policy are also
in [one video](https://www.youtube.com/watch?v=fSTNVyvqDPw).


https://github.com/user-attachments/assets/e72469f6-33c4-4588-9682-cf0d848952c3


*Demonstration collection (time-lapse): the operator behind the table teleoperates the RB5 with the leader arm
while the three cameras record.*

## Results

30 trials per policy over six item layouts, with the same layouts, layout rotation, and scoring. *all* is trained
on all 140 demonstrations; *no rec.* on the 100 normal demonstrations only, without the recovery demonstrations
(one deliberate missed grasp, then a re-grasp).

| | *all* (140 demonstrations) | *no rec.* (100 demonstrations) |
|---|---|---|
| Complete successes | 22/30 (73%) | 14/30 (47%) |
| Correctly placed items | 74/90 (82%) | 57/90 (63%) |
| Items grasped on the first attempt | 47/81 (58%) | 28/78 (36%) |
| Items with a miss, carried later | 27/34 (79%) | 34/50 (68%) |
| Trials with an order error | 2 | 10 |
| Median time of the successful trials | 66.6 s | 77.3 s |


https://github.com/user-attachments/assets/c82e1ac0-45e1-495b-9598-6ca73ade1885


*Same layout, same start: the policy trained on all demonstrations (top) and the one without the recovery
demonstrations (bottom), at 2x. In L6, where the RITZ lies nearest, the policy without them took the RITZ first, as
in 4 of its 5 L6 trials, and here put it in the large hole. In L3 it kept closing beside the Oreo until the time
limit, as in 3 of its 5 L3 trials. The reverse also occurred: in trials 11, 22, and 25 only the policy without the
recovery demonstrations succeeded. All trials are in the playlist.*

No item of *all* was released into a wrong compartment. Most failures began with a missed grasp, and four of
them drifted outward with each retry until they reached the workspace bound. Without the recovery
demonstrations, the policy grasped fewer items on the first attempt and broke the packing order more often,
while re-grasping after a miss changed little. Removing them also removes 24 complete three-item demonstrations,
so the comparison does not isolate the deliberate misses (see the paper).

<p align="center"><img src="docs/images/grasp_map.png" width="560" alt="Gripper closes on each item for both policies"></p>

*Where the gripper closed on each item over the 30 trials of each policy (large markers: the first close on the
item in a trial; blue: followed by a lift and a release over a container). The first closes of* all *cluster
closer to the layout's grasp point (median 39 against 52 mm), which matters most for the 4–5.5 cm wide snacks.*

## System

![System architecture](docs/images/architecture.png)

- **Teleoperation.** The leader arm is only read. Forward kinematics gives its wrist position, which is mapped,
  relative to a clutch press, to the RB5 tool position in cylindrical coordinates about the robot base axis
  (forward and back move along the arm, up and down change the height, a mode button turns the base). The
  gripper follows an analog trigger.
- **One command path.** Teleoperation targets and policy actions pass through the same command shaping
  (workspace, speed, singularity and joint limits, acceleration) and are streamed to the controller with
  `move_servo_l` at 50 Hz. The recorded action is the shaped target the robot executed.
- **Learning.** Robot states, targets, and the three camera streams share one clock; a converter builds a
  LeRobot dataset, and an ACT policy predicts Cartesian position targets and gripper commands. At run time,
  chunks are combined by time in a separate 50 Hz servo process.

## Paper and code

| Paper | Code |
|---|---|
| III-B Recording path | `teleop/loop.py` (50 Hz cycle), `teleop/cameras.py`, `teleop/gripper.py`, `teleop/episodes.py` |
| III-C Leader-follower mapping | `teleop/leader.py` (forward kinematics, filter, clutch), `teleop/mapping.py` |
| III-D Command shaping and safety checks | `teleop/follow.py`, `teleop/safety.py`, `teleop/preflight.py`, `configs/real.yaml` |
| IV-B Observation, action, dataset | `rb5_lerobot/data_format.py`, `rb5_lerobot/convert.py` |
| IV-C ACT training and execution | `rb5_lerobot/train.py`, `rb5_lerobot/policy.py`, `rb5_lerobot/run.py`, `configs/policy.yaml` |
| V Evaluation layouts and trials | `configs/eval_layouts.yaml`, `rb5_lerobot/layouts.py`, `scripts/37_layout_guide.py` |
| Camera position check before each run (not in the paper) | `rb5_lerobot/camera_check.py`, reference images in `assets/camera_refs/` |
| VI Close-level analysis (first-close offsets, grasp-map figure) | `scripts/41_attempt_analysis.py`, `scripts/38_eval_draft.py` |
| Videos (playlist, side-by-side comparison) | `scripts/40_eval_video.py`, `scripts/42_pair_video.py` |

The evaluation logs and trial judgments are not in this repository; the scripts in the last rows show how the
measures and videos were made from them. The trial videos are in the playlist above.

## Hardware

| Part | Model | Role |
|---|---|---|
| Follower robot | Rainbow Robotics RB5-850 (control box 8.4.4) | Six-joint arm that packs the items |
| Leader arm | Rainbow Robotics RB-Y1 leader (Dynamixel, U2D2) | Read-only input for teleoperation: right arm and clutch, left handle for the mode button and trigger |
| Gripper | In-house 3D-printed parallel gripper, Dynamixel MX-106 | Grasps the items; follows the trigger or the policy |
| Front camera | Intel RealSense D435 (RGB only) | Fixed, oblique view of the workspace |
| Top camera | Logitech C270 | Fixed above the item area, looking down |
| Grip camera | Logitech Brio 101 | On the gripper, sees the fingers |
| Host PC | Linux laptop, Intel i7-13700H, NVIDIA RTX A1000 | Teleoperation, recording, training, policy runs |

## Data and model

| | Hugging Face | Content |
|---|---|---|
| Dataset | [sunuk000/rb5-lunchbox-packing](https://huggingface.co/datasets/sunuk000/rb5-lunchbox-packing) | 140 teleoperated demonstrations, LeRobot format, three cameras, 30 Hz (CC BY 4.0) |
| Policy | [sunuk000/act-rb5-lunchbox-packing](https://huggingface.co/sunuk000/act-rb5-lunchbox-packing) | The *all* policy evaluated in the paper, final checkpoint at 100,000 steps (MIT) |

The *no rec.* policy was trained with the same settings on the normal episodes of the dataset, 0–48 and 65–115
(100 episodes); episodes 49–64 and 116–139 are the recovery demonstrations.

The policy is specific to this robot and workspace: its state input is the RB5 joint angles, and the images come
from the fixed camera positions shown above.

## Usage

Two conda environments: `rb5` (teleoperation, recording; `environment.yml`) and `lerobot` (LeRobot 0.6.1;
`environment_lerobot.yml`). Linux only.

```bash
python -m teleop --real --record                       # env rb5: demonstrations -> data/demos/<session>/
python -m rb5_lerobot.convert SESSION ... --name NAME  # env lerobot: -> LeRobot dataset
python -m rb5_lerobot.train NAME                       # ACT training
python -m rb5_lerobot.check TRAINING                   # offline check on recorded episodes
python -m rb5_lerobot.run TRAINING [--real]            # the policy drives the robot
```

Without `--real`, the robot runs in the controller's simulation mode. Read
`docs/real_first_run_checklist.md` before any real-robot run; the command shaping is not collision avoidance.

Guides: `docs/pipeline_guide.md` (demonstrations to policy runs), `docs/teleop_guide.md`,
`docs/data_rules.md` (how demonstrations and the evaluation were done), `docs/hardware.md`.

## Repository

- `teleop/` leader arm to RB5 teleoperation, recording; `rb5_lerobot/` dataset, training, policy runs
- `configs/` teleoperation (`real.yaml`, `sim.yaml`), learning and policy runs (`policy.yaml`), evaluation layouts
- `scripts/` numbered test and analysis scripts (`scripts/README.md`); `tests/` unit tests with fake devices
- `assets/` leader arm URDF (from rby1-sdk, Apache 2.0, see its LICENSE and NOTICE) and udev rules

The robot and leader arm images in the architecture figure were generated with ChatGPT (OpenAI, gpt-image)
from photographs of our hardware.

## Citation

```bibtex
@inproceedings{sun2027taskspace,
  author    = {Sun, Taeuk and Kim, Baekseok and Jahangir, Ariz and Oh, Paul},
  title     = {A Task-Space Imitation Learning System for Robotic Meal-Prepping},
  booktitle = {Proc. IEEE Annual Computing and Communication Workshop and Conference (CCWC)},
  year      = {2027},
  note      = {To appear}
}
```

## License

MIT (see `LICENSE`), except `assets/leader_arm/`, which keeps its Apache 2.0 license and NOTICE.

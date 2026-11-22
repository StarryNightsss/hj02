---
name: action-hints
description: 动作类约束的编辑指令写法。按动词给出模型能直接执行的画面改动，代码从这里读取。
---

# 动作编辑提示

## 为什么单独维护

动作不是「换个颜色」那样的一对一映射，需要同时描述**姿态 + 接触关系 + 动态感**。
泛泛写 `make them playing` 对图像模型没有信息量。

本文件按**动词**给出英文指令片段，`src/agent/instructions.py` 读取后拼接成完整指令。
换数据集时只需增删这里的条目，不用改代码。

## 格式

每个动词以 `## <原形>` 开头（play / chase / jump），下一段是英文指令正文。
动词的 -ing 变形由代码 `VERB_KEYS` 映射到原形。

## 写作原则

1. 写清**画面要变成什么样**，不要复述动词
2. 一条指令只改**一个动作要素**（朝向 / 接触 / 离地 / 速度感）
3. 保留任务指定的材质与表现媒介，用可见姿态表达动作，不强行改成有生命材质

---

# 互动类

## play

Change the participants' poses and orientation to show reciprocal playful
interaction appropriate to their existing structure. Use only objects required
by the target. Keep the same material and surface finish on every subject.

## fight

Change the pose so that the two subjects lean into each other with limbs raised
in a clash, bodies overlapping slightly and neither standing still.

## hug

Change the pose so that the two subjects wrap limbs around each other with their
bodies pressed together and heads close.

## kiss

Change the pose so that the two faces tilt toward each other with mouths meeting
and bodies leaning in.

## dance

Change the pose so that the subjects are caught mid-motion with limbs raised and
bodies turned, one off-balance step visible.

## shake hands

Change the pose so that one limb from each subject meets in the middle and grips
the other, with both arms extended forward.

## push

Change the pose so that the palms press against the other subject and the body
leans forward with legs braced behind.

## pull

Change the pose so that the hands grip the other subject and the body leans back
with weight on the rear legs.

## wrestle

Change the pose so that the bodies are tangled with limbs interlocked and one
subject is off balance.

## talk

Change the pose so that the two subjects face each other with mouths open and
heads slightly tilted, as if mid-conversation.

## look at

Change the pose so that the head and eyes of one subject turn toward the other,
with the gaze clearly directed at it.

## feed

Change the pose so that one subject extends food toward the other's mouth, with
the food touching the muzzle.

# 追逐类

## chase

Change the pose so that one subject leans forward mid-stride behind the other,
with both facing the same direction and a clear gap between them, and add motion
using movement poses appropriate to each participant's existing structure.

## follow

Change the pose so that one subject moves behind the other along the same heading,
with the rear one leaning forward and facing the leader.

## flee

Change the pose so that the leading subject leans away in mid-stride while looking
back over its shoulder, with the pursuer behind it.

## hunt

Change the pose so that the subject crouches low with the body flattened and the
head thrust forward, eyes locked on the target.

## escape

Change the pose so that the subject breaks away from the surrounding group with
the body twisted toward open space and limbs extended.

# 位移类

## jump

Make the subjects read as off the ground in a plausible jumping posture, using subject-appropriate structure.
Preserve plausible lighting and shadows; do not require all limbs to be extended.
If the frozen action has an object relation, make that relation legible relative to the bound object.
An airborne posture alone does not establish crossing an object. Do not add an obstacle for an object-free jump.

## fly

Raise the subjects fully into the air with wings or limbs spread and no ground
contact, and remove any shadow directly beneath them.

## hover

Lift the subjects in the air with limbs spread and hold them perfectly still
without any support beneath, removing ground contact shadows.

## fall

Tip the body backward or downward in mid-air with limbs flailing and no ground
contact, adding motion blur along the direction of travel.

## swim

Place the subjects in water with the surface around their bodies and their limbs
in a paddling stroke, and remove the ground contact beneath them.

## dive

Angle the body head-first downward into water with limbs streamlined along the
sides.

## run

Change the pose so that one or both feet are off the ground, the body is leaning
forward and the limbs are stretched in mid-stride, adding motion blur at the edges.

## walk

Change the pose so that one foot stays on the ground while the other is lifted,
with the body upright and the limbs positioned as in mid-step.

## climb

Change the pose so that the limbs grip a vertical surface, with the body angled
against it and no ground contact.

## crawl

Lower the body close to the ground with limbs planted and the torso dragging
forward, well below standing height.

## slide

Tilt the body along the sloped surface with limbs spread for balance and motion
blur behind.

## roll

Turn the body mid-rotation with limbs tucked, showing the side or back instead
of an upright front view.

## spin

Rotate the body mid-turn with radial motion blur around it and limbs pulled in.

## float

Suspend the subject on the surface with the body level and no contact beneath.

## sink

Lower the subject below the surface with only the upper part remaining visible.

## land

Keep the body pitched forward with limbs just touching the ground and knees
bent from the impact.

## take off

Lift the body with limbs pressed down and the torso rising, the feet barely
leaving the ground.

## stand up

Catch the subject mid-rise with the torso lifting and the limbs straightening
from a crouch.

## lie down

Lower the body toward the ground with limbs folding and the torso already
close to the surface.

## sit down

Lower the hips toward the support with knees bent and the torso tilting forward
for balance.

## get up

Shift the weight forward over the limbs with the rear lifting off the ground.

## turn

Rotate the head or body away from a straight-on view so the face is seen at an
angle.

# 持握类

## hold

Change the pose so that the subject's limbs clearly wrap around or support the
object, with the object resting against the body and no gap between them.

## carry

Change the pose so that the object is lifted and supported by the subject while
both move together, keeping the object in contact with the body.

## lift

Raise the object clearly off its support surface with the limbs extended
underneath it.

## raise

Lift the limb or object high above the head with the arm fully extended upward.

## grab

Close the fingers or claws tightly around the object with visible contact on
all sides.

## touch

Extend one limb until it meets the object's surface, closing the gap between them.

## point

Extend one limb toward the target with the digit aimed at it and the gaze
following the same direction.

## reach

Extend the limb toward the object with a visible gap remaining, as if about to
take it.

## catch

Change the pose so that both arms reach out toward the incoming object with the
hands open, and the object is close to or touching them.

## pick up

Bend or crouch down with one limb gripping the object on the ground and the
body starting to rise.

# 穿戴类

## wear

Change the pose so that the item sits on the correct part of the body and follows
its contours, instead of floating beside it.

## dress in

Cover the whole body with the garment so it follows every limb, with no part of
the body left uncovered where the garment should reach.

## put on

Catch the garment halfway onto the body, one limb through and the rest still
being drawn into place.

## take off

Pull the garment away from the body with part of it already clear of the limb.

# 饮食类

## eat

Change the pose so that the object reaches the mouth and part of it is inside or
just bitten, with the head tilted toward it.

## bite

Bring the teeth onto the object with the jaw visibly closed on it.

## drink

Change the pose so that the container is tipped against the mouth with the head
tilted back, instead of merely being held.

## sip

Touch the rim of the container to the lips with the head only slightly tilted.

## lick

Extend the tongue until it touches the object's surface.

## chew

Close the jaw repeatedly on food already inside the mouth, cheeks working.

## taste

Bring the food up to the mouth with the lips parted and the head tilted toward it.

# 骑乘类

## ride

Change the pose so that the subject sits astride the back of the other, with its
limbs on either side and clear body contact.

## sit on

Press the body's weight down onto the support with the hips resting on it and
the limbs draping over the edge.

## drive

Seat the subject behind the controls with both limbs extended to the wheel and
the eyes facing forward.

# 投掷类

## throw

Change the pose so that the arm is drawn back and extended, with the object
already leaving the hand and a visible gap between hand and object.

## kick

Change the pose so that one leg is extended toward the object with the body
balanced on the other, and the object shows the impact.

## hit

Bring the limb or tool onto the target with contact visible and the target
deformed or recoiling.

## punch

Extend the fist straight into the target with the shoulder driving behind it.

## shoot

Level the weapon at the target with the limb steady and the aim lined up.

## pass

Send the object through the air toward the other subject, with it already clear
of the passer's limbs.

## dribble

Keep the ball low beside the subject with a limb repeatedly meeting it and the
body leaning over it.

# 制造与使用

## write

Press the tip of the pen onto the paper with the hand steady above it and marks
forming on the page.

## draw

Press the tool against the surface with strokes visible and lines appearing
where it touches.

## paint

Press the brush onto the surface with pigment trailing behind it and colour
spreading along the stroke.

## cook

Stand the subject over the heat with ingredients in the pan and steam rising
from it.

## cut

Press the blade into the object with the two halves beginning to separate along
the line.

## chop

Raise the blade above the object mid-swing with the arms extended and the food
already scored.

## stir

Turn the tool through the contents with a swirl forming on the surface.

## pour

Tilt the container so its mouth points down toward the target with the contents
flowing out in a stream.

## open

Draw the lid or door partway back so the interior is partly visible instead of
fully closed.

## close

Bring the lid or door partway toward the frame, leaving a narrow gap.

## knock

Bring the knuckles against the door surface with the arm drawn back ready to
strike again.

## dig

Drive the tool into the ground with soil breaking loose and piling beside the
hole.

## build

Stack the components so they rise into a partial structure, with one piece
being placed on top.

## plant

Set the roots into the soil with the stem upright and the ground freshly
disturbed around it.

# 感知与发声

## read

Tilt the head down toward the pages with the eyes following the text and the
hands holding the book open.

## watch

Turn the head and eyes toward the object being observed, keeping the body
angled toward it.

## listen

Angle the ears or head toward the source of the sound with a still, attentive
posture.

## sing

Open the mouth wide with the head lifted and the chest expanded, as if mid-note.

## shout

Open the mouth wide with the neck extended forward and the brow lowered.

## cry

Show tears on the cheeks with the face crumpling and the shoulders drawn in.

## laugh

Lift the corners of the mouth with the head tipped back and the eyes crinkled.

## smile

Turn the corners of the mouth upward with the cheeks raised and the eyes soft.

## sleep

Close the eyes with the body settled low and the limbs relaxed and folded.

## wake

Open the eyes with the limbs stretching and the body still partly settled.

## smell

Bring the nose close to the object with the nostrils flared and the head tilted
toward it.

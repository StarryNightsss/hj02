---
name: material-hints
description: 材质属性出错时的编辑指令写法。按材质给出具体的视觉特征，代码从这里读取。
---

# 材质编辑提示

## 为什么要具体

"make it read as stone" 对图像模型没有信息量——它可能画出大理石纹、
斑马纹、水磨石纹，全看它联想到什么。

**必须写清这种材质的视觉签名**：表面质感、高光、边缘、颜色倾向。

## 格式

每条以 `## <材质>` 开头，下一段是英文短语，描述该材质的视觉特征。
`instructions.py` 读出后拼进 `Change the surface ... so that ...` 句式。

---

## stone

Make the surface read as carved stone: hard matte with fine granular speckles,
cool grey-white tones, chiselled tool marks along the contours, weathered edges,
and no soft fur, no hair strands, no glossy highlights.

## metal

Make the surface read as polished metal: reflective with sharp specular highlights,
visible environment reflections, cool silver or steel tones, crisp hard edges,
and no matte or fuzzy texture.

## wood

Make the surface read as wood: visible grain lines running along the length,
warm brown tones, matte finish with subtle sheen, and slightly uneven edges.

## glass

Make the surface read as clear glass: transparent with refracted background visible
through it, bright rim highlights along the edges, and hard smooth surfaces.

## plastic

Make the surface read as moulded plastic: smooth uniform finish, soft even sheen,
saturated flat colour, rounded edges with no visible grain.

## ceramic

Make the surface read as glazed ceramic: glossy smooth finish with bright reflections,
crisp evenly coloured surface, and clean sharp edges.

## marble

Make the surface read as marble: white base with grey veining that flows in irregular
curves, polished reflective finish, and crisp carved edges.

## bronze

Make the surface read as bronze: warm dark brown-gold tone, slight greenish patina
in the recesses, soft metallic sheen, and cast edges.

## gold

Make the surface read as gold: warm yellow reflective finish with strong specular
highlights and visible environment reflections.

## silver

Make the surface read as silver: cool bright reflective finish with sharp highlights
and a slightly bluish white tone.

## ice

Make the surface read as ice: translucent bluish white with visible internal cracks
and bubbles, frosty matte patches, and sharp crystalline edges.

## paper

Make the surface read as folded paper: matte with soft crease lines, slightly fibrous
texture, and thin edges.

## fabric

Make the surface read as woven fabric: soft matte finish with visible weave texture and
natural folds, no hard shiny surfaces.

## leather

Make the surface read as leather: soft pebbled grain, matte finish with subtle sheen,
and slight creasing at the folds.

## rubber

Make the surface read as rubber: matte dark finish with soft diffuse highlights,
smooth but not glossy, and rounded edges.

## fur

Make the surface read as natural fur: soft individual strands with visible depth
and directional flow, matte finish, no hard edges.

## feathered

Make the surface read as feathers: overlapping layered shapes with a soft edge,
fine centre shafts, and gentle sheen.

## scales

Make the surface read as scales: overlapping rounded plates with regular rows,
slight sheen along the edges, and visible relief.

## sponge

Make the surface read as sponge: porous with many small visible holes, soft matte finish,
and uneven squashy edges.

# stratacam × Three.js 对标

> 定位差异先说清：Three.js 是**浏览器实时渲染引擎**（WebGL/WebGPU，
> 60fps 交互），stratacam 是**离线、代码驱动的分层视频合成引擎**
> （CPU 软件光栅化，逐帧渲染成 mp4）。对标重点是借鉴它的
> **场景图组织、材质参数设计与加载器接口规范**，不是复刻 WebGL 管线。
>
> 状态图例：✅ 已实现 / 🟡 部分实现（有边界）/ ❌ 未实现。
> 本表按 0.6.0 更新。

## 十维度对照

### 1. 场景图与对象层级

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| Object3D 父子层级、变换继承 | ✅ | Geometry.add_child，父变换（位置/旋转/缩放）被子节点继承，递归绘制 | ✅ |
| Group / 场景根 | ✅ | Scene + Layer 列表；几何层级挂在 Layer 下 | 🟡 |
| 世界矩阵更新 | ✅ matrixWorld | transform_vertices 沿父链合成 | ✅ |
| 显隐/图层掩码 | ✅ layers | Layer.opacity/reveal；无掩码系统 | 🟡 |

### 2. 几何体与 BufferGeometry

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| 基本体（Box/Sphere/Cylinder/Plane…） | ✅ | Box/Cube/Sphere/Plane/Prism/Cylinder | ✅ |
| 自定义 BufferGeometry（顶点/法线/UV/索引） | ✅ | Mesh(vertices, faces, normals) + Face.uvs | ✅ |
| 实例化 InstancedMesh | ✅ | InstancedGeometry：同几何多实例批量绘制，逐实例变换/颜色 | ✅ |
| 几何合并/修改器 | ✅ BufferGeometryUtils | 无 | ❌ |

### 3. 材质体系（PBR）

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| MeshStandardMaterial（roughness/metalness） | ✅ 物理 PBR | Material.roughness/metalness **近似**（高光扩散+金属染色），非能量守恒 | 🟡 |
| MeshBasic/Lambert/Phong | ✅ | diffuse/specular/shininess 参数可调出近似 | 🟡 |
| 透明/双面 | ✅ | opacity + double_sided | ✅ |
| 自定义 ShaderMaterial | ✅ GLSL | 无着色器语言 | ❌ |

### 4. 纹理与环境贴图

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| 图像纹理 + UV | ✅ | Material.texture，透视校正、双线性、repeat/clamp | ✅ |
| 环境贴图 / PMREM | ✅ | 无 | ❌ |
| 法线/粗糙度贴图 | ✅ | 无 | ❌ |
| CanvasTexture / VideoTexture | ✅ | draw 回调生成图片可作纹理；无视频纹理 | 🟡 |

### 5. 光照模型

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| DirectionalLight | ✅ | Light | ✅ |
| PointLight（衰减） | ✅ | PointLight（range 衰减） | ✅ |
| SpotLight / HemisphereLight | ✅ | 无 | ❌ |
| 阴影贴图 | ✅ | 投影凸包模糊影（只落地面） | 🟡 |

### 6. 相机与控制器

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| PerspectiveCamera | ✅ | focal_length 透视投影 | ✅ |
| OrbitControls（交互） | ✅ | 无交互；Camera.orbit 是脚本化环绕镜头 | 🟡（定位不同） |
| 镜头语言（推拉/希区柯克/呼吸） | 手工动画 | Camera moves 一等公民 | ✅（我们的主场） |

### 7. 渲染管线（后处理）

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| 深度缓冲 | ✅ GPU | ✅ CPU 逐像素深度缓冲（几何层共享） | ✅ |
| EffectComposer 后处理链 | ✅ | scene.post_process 链：Bloom/ColorGrade/Vignette | 🟡（基础 pass） |
| 抗锯齿 MSAA | ✅ | 无 | ❌ |
| 色调映射（ACES 等） | ✅ | ColorGrade 近似调色，无 ACES 曲线 | 🟡 |

### 8. 动画系统

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| 关键帧轨道（位置/旋转/缩放） | ✅ KeyframeTrack | Keyframe + AnimationClip，缓动插值 | ✅（基础版） |
| 骨骼动画 / morph | ✅ | 无 | ❌ |
| 动画混合器 | ✅ AnimationMixer | 无混合，单 clip 驱动 | 🟡 |

### 9. 加载器生态

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| OBJLoader | ✅ | load_obj（.mtl 基础材质） | ✅ |
| GLTFLoader | ✅ 全功能 | load_gltf 静态网格基础版（忽略骨骼/动画） | 🟡 |
| FBXLoader / STL / PLY | ✅ | 无 | ❌ |
| 加载器接口规范 | Loader 基类+回调 | 函数式 load_*(path, size=...) -> Geometry | 🟡 |

### 10. 性能

| 能力 | Three.js | stratacam | 状态 |
|---|---|---|---|
| 实时帧率 | 60fps GPU | 离线渲染，540×960 几何帧约 0.1–1s | ❌（定位不同） |
| 批量绘制 | InstancedMesh/合批 | InstancedGeometry 共享网格与光栅化 | 🟡 |
| 并行渲染 | 单线程+GPU | render(workers=N) 多进程逐帧并行 | ✅ |

## 借鉴落地（0.6.0）

- **场景图层级**：`parent.add_child(child)`，变换继承、递归绘制，
  对应 Object3D。
- **PBR 风格参数**：`Material(roughness=…, metalness=…)`，
  参数语义对齐 MeshStandardMaterial，内部是近似模型（文档明说）。
- **后处理链**：`scene.post_process = [BloomPass(...), VignettePass(...)]`，
  对应 EffectComposer 的 pass 链组织方式。
- **实例化渲染**：`InstancedGeometry(template, instances=[...])`，
  对应 InstancedMesh。
- **加载器接口**：`load_obj` / `load_gltf` 返回可直接
  `scene.add_geometry(...)` 的对象，对应 Loader 产出 Object3D 的习惯。

明确不复刻：WebGL 管线、GLSL 着色器、实时交互控制器、GPU 性能模型。
stratacam 的帧预算花在离线画质与镜头语言上，不花在实时帧率上。

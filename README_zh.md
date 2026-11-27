# Gear 360 双鱼眼 → 等距圆柱（Equirectangular）转换器

[English](README.md) | 中文

面向三星 **SM-R210（Gear 360 2017）** 的 Python 转换工具。它把直接从存储卡拷贝出来的
`5792×2896` 双鱼眼照片，转换成可被 VR 播放器、Google 街景、YouTube 360 等识别的
`5760×2880` 等距圆柱全景图。

## 安装

```bash
python3 -m pip install --target .deps -r requirements.txt
```

依赖装在 `.deps/`（已加入 `.gitignore`，不入库）；`run.sh` / `run_gui.sh` 会自动把它
加入 `PYTHONPATH`。也可以自己创建虚拟环境后直接运行 `stitch.py` / `gui.py`。

## 图形界面（推荐）

```bash
./run_gui.sh
```

界面按常见转换软件的布局设计：添加单张图片或整个文件夹，指定输出目录，
选择尺寸预设（原生 / 4K / 2K / 1K，也可手动填宽高）和 JPEG 质量，然后点击
「开始转换」。转换在后台线程执行，进度条实时更新，日志区显示每张图的结果；
过程中可随时「取消」。输出文件命名为 `<原名>_eq.JPG`，默认保留 EXIF 并写入
全景标记。窗口右上角的语言菜单可在中英文之间切换。

GUI 依赖 tkinter（`run_gui.sh` 使用系统 `python3`，需自带 tkinter）；命令行工具不依赖
tkinter，两种方式共用 `.deps/` 里的同一份依赖。

## 命令行

```bash
# 单张图片
./run.sh Input/photo.JPG -o output/photo_eq.JPG

# 批量转换整个目录（默认输出到每张图片旁边的 *_eq.JPG）
./run.sh Input/ --outdir output

# 指定输出尺寸和接缝宽度
./run.sh Input/photo.JPG -o output/pano.jpg --width 4096 --height 2048 --blend 8
```

也可以自己创建虚拟环境：

```bash
python3 -m venv .venv-new
.venv-new/bin/pip install -r requirements.txt
.venv-new/bin/python stitch.py Input/photo.JPG -o output/pano.jpg
```

> 说明：依赖统一放在 `.deps/`，`run.sh` / `run_gui.sh` 会自动将其加入 `PYTHONPATH`。

### 常用选项

| 选项 | 说明 |
|---|---|
| `-o FILE` | 单张输入时指定输出文件 |
| `--outdir DIR` | 批量输出目录 |
| `--width / --height` | 输出尺寸（默认 `5760×2880`，随输入尺寸等比缩放） |
| `--blend DEG` | 重叠区软接缝宽度，默认 `8°`；`0` 为硬接缝 |
| `--theta-max DEG` | 鱼眼圆最大入射角，默认 `98.2°` |
| `--quality N` | JPEG 质量，默认 95 |
| `--tile-rows N` | 分块行数，内存紧张时调小 |
| `--no-exif / --no-xmp` | 不复制 EXIF / 不写入 GPano XMP 全景标记 |
| `-q` | 静默模式 |

## 几何模型与 SM-R210 参数

转换采用**反向映射**：对输出全景图的每个像素求球面方向，再分别投影到两个鱼眼镜头，
最后在重叠区域做加权融合。这样不会出现空洞，且能保证亚像素几何精度。

| 参数 | 数值（原生 5792×2896） |
|---|---|
| 投影模型 | 等距鱼眼（equidistant / theta），`r = f·θ` |
| 左镜头中心 | `(1447.56, 1449.11)` |
| 右镜头中心 | `(4343.25, 1449.30)` |
| 鱼眼焦距 | `f = 851.08 / 850.67 px/rad` |
| 单镜头视场角 | 约 `196°`（`θ_max = 98.2°`） |
| 两镜头旋转 | fitted 3×3 旋转矩阵（近似绕 X/Y 轴各 90°） |
| 默认输出 | `5760×2880`（与相机 App 生成结果一致） |

这些参数不是查表猜的，而是用 **8 组原始图 + 相机自带 App 生成的 `_eq.JPG`**
作为真值，通过 SIFT 特征匹配 + 鲁棒最小二乘拟合得到的：

- 共 5654 个有效匹配点（剔除 6% 离群点后 5318 个）；
- 中位角度残差 **0.05°**，p90 为 **0.16°**；
- 还额外拟合了两个圆心和鱼眼焦距，以消除装配误差。

重叠区接缝宽度也做了实测扫描：`8°` 软接缝与相机自身拼接结果最接近；`0°`（硬接缝）
也能工作但边缘略有跳变。编码器使用双线性重采样，输出 JPEG 时复制原图 EXIF
（相机型号、曝光、时间等）并写入 Google GPano XMP 标记。

## 验证

```bash
# 与参考图逐张比较（需自行把参考图放到 Input/eq/）
PYTHONPATH=.deps python3 validate.py

# GUI 启动自检（不进入主循环）
./run_gui.sh --self-test
```

开发阶段用最初 8 张样图测得的结果：

| 指标 | 范围 |
|---|---|
| MAE（0–255） | 1.26 – 2.88，平均 **1.92** |
| RMSE | 2.66 – 5.96 |
| PSNR | **32.6 – 39.6 dB** |

差异主要来自 JPEG 再压缩与重采样，几何误差可以忽略。

## 项目结构

```
gui.py                     GUI 入口
run_gui.sh                 GUI 启动脚本（带本地依赖）
stitch.py                  命令行入口
run.sh                     命令行启动脚本（带本地依赖）
validate.py                与参考图对比的质量验证脚本
gear360_stitch/
  calibration.py           SM-R210 标定参数与缩放
  projection.py            反向映射、分块重采样、重叠区融合
  metadata.py              EXIF 复制与 GPano XMP 写入
  cli.py                   参数解析与批量处理
  gui.py                   桌面界面、后台线程与进度/取消
Input/                     输入目录（当前为空，自行放入原始图）
Input/eq/                  可选的参考图目录，供 validate.py 使用
```

## 注意事项

- 本工具针对 **SM-R210 / 5792×2896** 校准。若输入是缩放过的图片，会按宽度自动等比缩放参数；
  若是其它机型（如 SM-C200 / 7776×3888），需要重新标定，不能直接套用。
- 输出采用与相机一致的朝向；如需旋转 panorama，请用常规图像旋转工具处理。
- 分块处理使峰值内存保持在百 MB 量级，`--tile-rows 128` 可进一步降低。

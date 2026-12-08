# 桌面打包与发布边界

项目代码允许依 `AGPL-3.0-only` 条款使用、修改和分发，包括商业使用；完整条件见 [LICENSE](../LICENSE) 与 [LICENSE_SCOPE.md](../LICENSE_SCOPE.md)。源码可获取不等于发行资源齐备，也不代表第三方软件、模型和游戏素材的交付条件已经落实。本文不改变 `release-policy.json` 或任何既有批准状态。

## 实际构建入口

桌面目录包由 [tools/build_desktop.py](../tools/build_desktop.py) 驱动 [packaging/desktop.spec](../packaging/desktop.spec)。在项目根目录、满足下述前置条件后运行：

```sh
python -B tools/build_desktop.py --output out/desktop-candidate
```

`--output` 必须是项目 `out/` 下尚不存在的目录；省略时使用带时间戳的新目录。脚本先检查并复制输入到 staging，再用 `uv sync --locked --no-dev --group build` 创建独立构建环境，随后调用 PyInstaller。不要跳过入口直接运行 spec；spec 依赖该流程提供的 staging 和构建身份。

产物目录为 `<输出目录>/dist/AzurPromilia-AutoPilot/`，当前 spec 创建的入口是 `APAP-实机.exe`。脚本同时生成 `build-info.json`、`artifact-manifest.json` 和第三方通知材料；这些材料用于核对工程身份，不能代替许可或发布批准。

## 当前前置条件与缺项

- 使用 Windows 构建环境，准备符合 `pyproject.toml` 的 Python、可用的 uv 及锁定依赖；前端环境和使用说明见 [README](../README.md)。
- 先生成 `frontend/dist/index.html` 及配套前端产物；桌面脚本不会替代前端构建。源码、依赖锁、许可原文、资源 catalog 和程序素材必须满足脚本的 `REQUIRED_INPUTS` 检查。
- `special_kibo_outputs/patrol_routes_baseline.json` 是强制输入，当前源码树缺少公开 baseline，因而尚不能通过现有构建前置检查。不能从用户运行数据中随意取文件顶替；补齐文件还需确认来源与适用许可。
- `PROGRAM_MAP_ASSETS` 中的识别图像、模型和地图辅助数据会随程序收集。完整地图、点位、OCR 权重等仍有独立资源要求；仅有源码或推理依赖不能证明功能所需资源齐全。
- child native 宿主及其依赖是否完整入包、在冻结目录中是否可用，仍需按最终制品核实。现有 spec 的 pythonnet／WebView2 收集和原生文件清单不能单独证明该宿主已经完整交付，此约束尚未解决。
- 目标机器需要 Windows WebView2 Evergreen Runtime；系统 Runtime 与包内 SDK 文件分别核对。

`--offline` 仅要求 uv 使用本机缓存的锁定依赖，不会补齐缺失输入或资源。`--local-brand` 只允许本机使用已记录身份的品牌素材，仍保留 `not_approved`，不能据此认定可公开分发。

## 交付时核对

1. 对照最终目录包核实实际入口、child native 宿主、必要资源、运行依赖及支持环境；构建成功不等于运行验证完成。
2. 保留 [NOTICE](../NOTICE)、[许可清单与原文](../LICENSES/README.md)，按最终交付版本核对 [第三方待核项](THIRD_PARTY.md) 和 [素材来源](ASSET_SOURCES.md)。原生组件的对应源码、通知及适用的替换／重链接安排需落到交付材料。
3. 提供与制品版本对应的项目源码及所需构建、安装脚本，按实际交付方式履行 AGPL 条款；普通仓库首页不能代替准确版本的对应源码。
4. 核实制品、构建身份、文件哈希与随包说明一致，排除用户配置、日志、截图、缓存和凭据。通知文档若在包内改名或搬移，其链接也须按交付目录核对。

当前脚本将制品标记为本地工程验收包，并写入 `commercial_status: unapproved`。整理文档、收集许可或完成工程检查均不会改变该状态；公开交付前仍需落实上述实际缺项及适用许可条件。

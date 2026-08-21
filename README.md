# 扭力计测试工具

面向 LN2000 型仪表的 Windows 本地桌面测试工具。程序通过 RS232 接收测量值，按用户自定义测试点完成顺/逆时针测试、计算判定、MySQL 历史保存和报告导出。

源码中的类、方法、参数和数据库字段均配有中文注释；集中说明见 `docs/代码与数据库中文说明.md`。

## 当前版本功能

- V1 协议：9600、8N1、9 字节数据帧。
- 流式拆帧：支持半包、粘包、多帧和前导噪声。
- 解码方向、单位、小数位、超载、峰值/跟踪和量程档。
- lbf·in、kgf·cm、N·m、kgf·m、lbf·ft 自动换算为 N·m。
- 顺时针和逆时针位于同一张实线网格表中，前3行为顺时针、后3行为逆时针；测试点默认空白，可只填写需要测试的1～3个点，每点采集三次。
- 自动计算平均值、相对误差和重复性，双方向参与总判定。
- MySQL 保存完整测试记录和每一次原始串口数据，不覆盖同一出厂编号的历史。
- 严格按参考版式生成210×148 mm横向A5检测证书PDF，并支持Word原始记录和Excel测试记录导出。
- 内置模拟读数，未连接仪表时也能演示流程。

## 目录

```text
torque_test/               Python程序
templates/                 A5证书PDF、原始记录Word和Excel模板
scripts/init_mysql.sql     MySQL初始化脚本
scripts/run_windows.bat    Windows首次安装及启动
scripts/build_windows.bat  Windows绿色版打包
tests/                     协议和计算测试
config.example.toml        配置样例
```

## Windows 部署

建议安装 Python 3.12 x64 和 MySQL 8.0。先以管理员身份初始化数据库：

```powershell
mysql -u root -p < scripts\init_mysql.sql
```

复制配置并确认数据库密码：

```powershell
copy config.example.toml config.toml
```

样例 SQL 创建的账号密码是 `torque_app / TorqueTest@2026`，应在正式部署前修改 `scripts/init_mysql.sql` 和 `config.toml` 中的密码。

首次运行不要直接执行 `python -m torque_test.main`，因为系统Python通常没有项目依赖。
在项目根目录双击：

```text
start_windows.bat
```

脚本会自动创建 `.venv`、检测并安装PySide6等依赖、复制配置并启动程序。首次安装依赖需要互联网，之后运行不需要互联网。

如果目标电脑不能联网，先在一台能联网的Windows电脑运行：

```text
scripts\download_windows_wheels.bat
```

然后把包含 `wheels` 目录的整个项目复制到目标电脑，再双击 `start_windows.bat`。

需要生成可复制到其他电脑的绿色版本时，在 Windows 上运行：

```text
scripts\build_windows.bat
```

输出目录为 `dist\TorqueTest`。部署时将整个目录复制到目标电脑，首次运行后在程序同级目录检查 `config.toml`。

## 开发启动

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
cp config.example.toml config.toml
.venv/bin/python -m torque_test.main
```

运行测试：

```bash
.venv/bin/python -m pytest
```

## 串口使用

1. 使用标准 RS232 电平接口或可靠的 USB 转 RS232 适配器。
2. 仪表设置为命令方式。
3. 软件选择串口并连接。
4. 在总表对应方向区域直接双击测试点单元格，填写需要测试的1～3个标称值；其余行保持空白。
5. 选中测试点，对扭力扳手施加载荷后按仪表【打印】键。
6. 第一次、第二次和第三次打印依次填入对应列；第三次完成后计算平均值、相对误差、重复性和判定。
7. 点击“生成证书 PDF”，软件把界面资料和顺时针3次仪表读数写入单页A5证书。

连续输出模式约 30 帧/秒，不建议用于逐点人工检定。后续版本会加入连续模式采样节流。

## 独立串口诊断

Windows双击：

```text
serial_diagnostic_windows.bat
```

也可以在命令行指定COM口：

```bat
.venv\Scripts\python.exe serial_diagnostic.py --port COM3 --baudrate 9600 --duration 15
```

诊断工具会分别判断串口能否打开、是否收到字节、V1协议是否有效，并把原始十六进制报文和结论保存到`logs\serial_diagnostic_时间.txt`。如果数据具有`55 55 ... AA AA`的15字节特征，会提示疑似V2协议。

## 计算公式

当前默认兼容旧版程序：

```text
平均值 = 读数之和 / 读数次数
相对误差 = (标称值 - 平均值) / 平均值 × 100%
重复性 = (最大值 - 最小值) / 平均值 × 100%
```

将 `config.toml` 的 `error_formula` 改为 `nominal`，可把相对误差分母切换为标称值。

# Studio 国内站受限入口

实验性支持，以 vast-enterprise/tripo-cli v0.6.0 源码为依据。已做离线测试，国内站邮箱登录、余额和生成接口尚未实测。无需浏览器扩展。原版 tripo-mcp.py 仍具备全部权限，请勿将它当作受限入口。

## 离线预检

使用 Python 3.9 或更高版本。在可信、其他进程不能随意改写的目录放置 front、back、left、right 四张图片。每个方向只放一个文件，扩展名使用 .png、.jpg 或 .jpeg，每张最多 10 MiB。

~~~sh
python -I studio_cn.py check --images ./views
python -I studio_cn.py mcp --images ./views
~~~

第二条命令启动 stdio MCP。配置客户端时使用脚本和素材目录的绝对路径。仅提供无参数工具 studio_cn_check。工具检查文件名、文件头、大小、链接和内容重复，不解码图片或判断实际视角。缺图时请补独立视角。原图元数据会随图片上传，请事先检查。

## 可选的交互式终端

仅在已独立核实 CLI 来源和构建摘要后使用。勿把 Go 模块摘要当作可执行文件 SHA-256。此仓库不下载或附带二进制程序。固定的摘要只能检测文件变化。

~~~sh
python -I studio_cn.py balance --cli ABSOLUTE_CLI_PATH --sha256 TRUSTED_EXE_SHA256
python -I studio_cn.py submit --images ./views --cli ABSOLUTE_CLI_PATH --sha256 TRUSTED_EXE_SHA256
~~~

先单独测试 balance。确认输入 LOGIN 后，底层 CLI 将要求邮箱及验证码。请在私人终端操作，输入可能回显。临时配置指定 auth-cn.tripo3d.com、api-cn.tripo3d.com/v2/studio 和 studio.tripo3d.com。子进程不会继承开发者密钥或自定义站点变量。Go CLI 在临时目录内明文保存会话，正常退出时清理。强制终止可能残留 studio-cn- 前缀目录。该机制不能隔离恶意可执行程序。

submit 会重新登录并检查余额。需在终端准确输入 UPLOAD AND SPEND 才会上传四张图并请求一次私密、无纹理、详细几何模型。使用 CLI 默认模型。没有报价或扣费上限，请先自行核对价格。提交后仅返回任务 ID，在 Studio 中查看结果。超时、解析失败等情况下，先核实任务历史以免重复扣费。

运行 python -m unittest -v 执行测试。新增测试模拟登录、余额及提交，没有连接真实账号。

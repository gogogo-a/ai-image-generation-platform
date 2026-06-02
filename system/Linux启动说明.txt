Linux 启动方式

1. 解压压缩包。
2. 进入 system 目录。
3. 执行：

chmod +x start_linux.sh
./start_linux.sh

默认会从 9001 开始检测端口，自动选择可用端口。
启动成功后，终端会显示访问地址。

常用命令：

./start_linux.sh start
./start_linux.sh stop
./start_linux.sh restart
./start_linux.sh status
./start_linux.sh logs

如果服务器防火墙没有开放端口，需要放行启动时显示的端口。

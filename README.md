# zvideo-302-proxy

[English](#english) | 中文

一个跑在 Emby 前面的轻量反向代理：播放 `.strm` 影片时，不经过本机中转视频流，而是给播放器返回 **302 跳转**，让播放器直连网盘的真实地址取流。Emby 只负责海报、元数据和跳转响应。

A lightweight reverse proxy that sits in front of Emby: when a `.strm` video is played, it answers the player with a **302 redirect** to the real file URL instead of relaying the video stream through your own server. Emby only handles posters, metadata and the redirect.

## 为什么需要它 / Why

- Emby 原生播放 `.strm` 时，视频流量要经过服务器中转，占用服务器的上行带宽和出口流量。
- `.strm` 文件里本来就存着网盘直链，播放器完全可以直接去取。
- 这个代理拦截 Emby 的播放请求（`/videos/{id}/stream`），找到对应的 `.strm` 文件，读出直链，302 跳转过去。其他所有请求（海报、元数据、API）原样透传给 Emby。
- 视频数据不经过你的服务器，只走网盘的 CDN；一台小内存的 NAS / VPS 也能带得动。

## 工作原理 / How it works

1. 监听 `LISTEN_PORT`（默认 `8028`），上游是 Emby（默认 `127.0.0.1:8021`）。
2. 播放器请求 `/videos/{id}/stream` 时：
   - 先查内存缓存；没有就向 Emby 请求 `PlaybackInfo`，从返回的 JSON 里解析出 `.strm` 文件路径并缓存；
   - 在本机找到 `.strm` 文件，读取第一行非注释内容，即真实直链；
   - 如果直链是内网地址，先向它发一个 `HEAD`（失败则 `GET Range: bytes=0-0`）拿到它的 302 目标；
   - 返回 `302 Location: <直链>` 给播放器。
3. 其他请求原样转发给 Emby；JSON 响应会被扫描，把里面的 `.strm` 路径也记入缓存。

## 部署 / Deployment

零依赖，只需要 Python 3（标准库）。

```bash
# 1. 改顶部三行配置
#    UP_HOST / UP_PORT：你的 Emby 地址；LISTEN_PORT：对外监听端口
# 2. 直接运行
python3 zvideo-302-proxy.py
```

长期运行建议用 systemd（示例 `/etc/systemd/system/zvideo-302-proxy.service`）：

```ini
[Unit]
Description=Emby .strm 302 proxy
After=network.target

[Service]
ExecStart=/usr/bin/python3 /usr/local/bin/zvideo-302-proxy.py
Restart=always

[Install]
WantedBy=multi-user.target
```

也可以用 Docker：把脚本挂载进任意 `python:3-slim` 容器跑起来即可。

> 注意：脚本里 `find_strm()` 的候选路径包含极空间（ZSpace）的挂载目录（`/tmp/zfsv3/...`、`/data_n002/...`），在其他系统上如果 Emby 返回的 `.strm` 路径本机可直接访问，也能正常工作；否则按你的实际路径改一下候选列表即可。

## 配置 / Configuration

文件顶部：

```python
UP_HOST, UP_PORT, LISTEN_PORT = "127.0.0.1", 8021, 8028
```

| 变量 | 说明 |
| --- | --- |
| `UP_HOST` / `UP_PORT` | 上游 Emby 的地址和端口 |
| `LISTEN_PORT` | 本代理的监听端口；播放器改连这个端口 |

客户端连 `http://你的服务器:8028`，其余用法和直连 Emby 一样。

## English

**Problem:** Emby relays `.strm` video streams through your server, burning your uplink bandwidth and egress traffic — even though the `.strm` file already contains a direct link the player could fetch itself.

**Solution:** this proxy sits in front of Emby (default `:8028`, upstream Emby `127.0.0.1:8021`). It intercepts playback requests (`/videos/{id}/stream`), resolves the matching `.strm` file (via a `PlaybackInfo` lookup against Emby, with an in-memory cache), and answers the player with a `302` redirect to the real file URL. Everything else — posters, metadata, API calls — is proxied through to Emby untouched. Video bytes never touch your server; they come straight from the cloud drive's CDN.

Zero dependencies, Python 3 standard library only. Edit the three variables at the top of the script, run `python3 zvideo-302-proxy.py`, and point your players at the proxy port. The `.strm` lookup paths include ZSpace NAS mount points (`/tmp/zfsv3/...`, `/data_n002/...`); on other systems it works as long as Emby's reported `.strm` path is readable locally, or adjust the candidate list in `find_strm()`.

## License

MIT

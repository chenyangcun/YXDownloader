# YX Downloader (云效知识库下载器)

一个用于自动下载阿里云云效（Aliyun Thoughts）知识库文档的命令行工具。它能够保留目录结构并将文档导出为 Markdown 格式。

## 功能特性

*   **自动爬取**: 递归发现工作区中的所有文档和文件夹。
*   **保持结构**: 在本地完全复制云效上的文件夹层级结构。
*   **Markdown 导出**: 自动处理 "导出为 Markdown" 的 UI 交互。
*   **身份验证**: 支持通过配置文件或命令行参数进行 Cookie 认证。
*   **断点续传**: 自动跳过本地已存在的同名文件。

## 安装步骤

1.  克隆本项目:
    ```bash
    git clone https://github.com/your-username/yx_downloader.git
    cd yx_downloader
    ```

2.  安装依赖:
    ```bash
    pip install -r requirements.txt
    playwright install chromium
    ```

3.  (可选) 全局安装:
    ```bash
    sudo ln -s $(pwd)/yx_downloader.py /usr/local/bin/yx_downloader
    ```

## 配置说明

创建一个配置文件来存储你的认证 Cookie。
工具会按以下顺序检查配置文件:
1.  `--config <路径>` (如果指定)
2.  `./yx_config.json` (当前目录)
3.  `~/.yx_config.json` (用户主目录)

**配置模板:**
项目中提供了一个示例文件 `yx_config.json.example`。
```json
{
    "cookie": "your_cookie_string_here"
}
```
*提示: 请从浏览器开发者工具 (F12 -> Network) 中获取 Cookie 字符串。*

## 使用方法

下载整个工作区非常简单，只需提供工作区“概览”页面的 URL。

```bash
python3 yx_downloader.py --url https://thoughts.aliyun.com/workspaces/<id>/overview
```

或者使用全局命令（如果已安装）：
```bash
yx_downloader --url https://thoughts.aliyun.com/workspaces/<id>/overview
```

## 参数说明

*   `--url`: **(必填)** 工作区概览 URL (例如 `https://thoughts.aliyun.com/workspaces/.../overview`)。
*   `--output`: 文件的保存目录 (默认: 知识库名称)。
*   `--sync`: 启用同步模式，仅下载新增或更新的文档 (基于最后修改时间)。
*   `--cookie`: 通过命令行传入 Cookie (会覆盖配置文件中的设置)。
*   `--config`: 自定义配置文件的路径。

## 同步模式 (Sync Mode)

使用 `--sync` 参数可以启用增量同步功能。工具会在下载目录中维护一个 `.yx_metadata.json` 文件。

```bash
yx_downloader --url ... --sync
```

**逻辑说明:**
1.  如果本地文件不存在，下载文件。
2.  如果本地文件存在，对比云端最后更新时间。
3.  仅在云端更新时间晚于本地记录的时间时，才重新下载。

## 许可证 (License)

MIT

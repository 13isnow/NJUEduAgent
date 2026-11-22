# 课程 RAG 使用指南

课程 RAG 就是**先翻课程资料，再回答**。比如你问“卢瑟福散射实验中，哪些现象支持核式模型？”，RAG 负责从老师选定的课程资料里找原文，NJUEduAgent 再请聊天模型根据原文回答。学生在 NJUEduAgent 里提问就行。
这里采用RAGFlow框架实现，当前阶段暂时采用本地部署，后续可考虑使用远程服务器。


## 1. 怎么本地部署 RAGFlow？（可选）

1. 先装好带 Compose 的 Docker，启动 Docker。准备至少 4 核 CPU、16 GB 内存、50 GB 空间。
2. 在 **NJUEduAgent 项目以外**选一个文件夹，打开终端，下载指定版本：

   ```sh
   git clone --branch v1.0.0 --depth 1 https://github.com/infiniflow/ragflow.git
   cd ragflow/docker
   ```

3. 启动前先改掉 RAGFlow 默认密码。本机使用时，把管理页面、文件存储和搜索服务的端口限制为仅本机能访问；不要把默认配置直接放到公网。连接远程服务器时用 HTTPS。
4. 在刚才的 `ragflow/docker` 文件夹运行以下命令。第一条启动服务；第二条检查服务能否响应。这里用的是默认本机地址，如果改过端口，就把地址换成实际值。刚启动时可能还没准备好，等一会儿再检查。

   ```sh
   docker compose -f docker-compose.yml up -d
   curl --fail http://127.0.0.1/api/v1/system/healthz
   ```

5. 打开 RAGFlow 管理页面，配置一个支持中文的**嵌入模型**。它不是用来写答案的，而是帮系统找到意思相近的文字。先确认它能处理一份测试材料，用默认搜索设置即可，不必再装给搜索结果重新排序的模型。负责写答案的**聊天模型**在 NJUEduAgent 里配置。


## 2. 老师怎么使用？

1. **上传课程资料。** 在 RAGFlow 新建一个数据集，选好刚才的嵌入模型，上传课程资料。等 RAGFlow 读出文字、切成小段并建好搜索索引。
   2**写下这门课允许查哪些文件。** 照[发布清单样例](../../../config/rag/course-release.example.json)建一个本机文件，例如 `../../../config/rag/local/rutherford-v1.json`。填上课程名对应的编号（`course_id`）、这版资料的编号（`release_id`）和 RAGFlow 里的数据集编号（`dataset_id`）。在 `documents` 里逐份填入老师核对过的文件编号（`document_id`）、标题和出处。这里填真实编号，不填文件名代替编号。名单至少有一份文件，同一编号不能写两次。


## 3. 怎么让 NJUEduAgent 连上RAGFlow？

先按[项目 README](../../../README.md)安装 Python 依赖、配置聊天模型。然后打开 **NJUEduAgent 项目根目录的 `../../../.env`**，不是 RAGFlow 的 `docker/.env`。第一次配置可以照下面填：

```dotenv
RAG_ENABLED=true
RAGFLOW_BASE_URL=http://127.0.0.1
RAGFLOW_API_KEY=替换成实际的检索密钥
RAG_COURSE_RELEASE=config/rag/local/rutherford-v1.json
RAG_TIMEOUT_SECONDS=10
```

这五行依次告诉程序：**打开课程问答、去哪里查、用什么密钥查、只查哪份名单、最多等几秒钟检索结果**。地址写到主机和端口为止，不加 `/api/v1`；有单独检索地址时填检索地址。清单路径从 NJUEduAgent 根目录算起。若在终端里也设过同名环境变量，程序优先用终端里的值。配完回到第 1 节提问。


## 4. 没得到答案，先看屏幕提示

| 屏幕提示 | 发生了什么 | 先做什么 |
| --- | --- | --- |
| 课程配置不可用（或提示未启用） | 程序还没开始查。名单没配好时，它不会改成搜索所有文件。 | 检查 `RAG_ENABLED`、清单路径和里面的编号。 |
| 当前课程材料不足以回答 | 可能是一段可用原文也没找到，这时根本不会问聊天模型；也可能是找到了文字，但模型认为这几段答不了这道题。 | 在管理页面搜一句你确定在 PDF 里的话，再看这份 PDF 是否处理完成、是否在名单里。 |
| 课程检索暂不可用 | 这次没能正常查完，不代表课件里没有答案。 | 先看 RAGFlow 是否启动，再查检索地址、密钥和超时设置。若提示返回的资料不属于这门课，核对版本和文件编号，不要取消名单限制。 |
| 仅展示检索原文 | 课件找到了，但模型没能回答，或它交回的格式、引用不对。比如只找到 3 段，它却引用了第 9 段。程序会收起整份模型答案，只列真正找到的文字。 | 原文可以直接读；要恢复自动回答，再检查聊天模型的连接，以及它能否按要求返回带引用编号的 JSON。 |



参考 [RAGFlow v1.0.0](https://github.com/infiniflow/ragflow/tree/v1.0.0)。
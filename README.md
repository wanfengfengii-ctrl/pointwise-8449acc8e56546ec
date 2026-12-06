# 西厅讲座双语答疑服务

社区公益讲座的场务登记场次，主持按受理顺序答复，志愿译员实收原答后可直接刊出，或请主持就原题补充一次。观众按实际刊出序跟读和确认。散场先关收问入口，旧题办完且正式刊出后，场务分享固定的双语答疑册。

## 运行

需要 Python 3.11 标准库。示例使用临时目录和系统分配的环回端口，退出时释放资源。在控制台物化项目后，第一条命令执行完整回归。

```sh
python3 -B check_project.py
python3 -B demo.py
```

要持续运行，在项目目录的两个终端分别启动服务，将 SQLite 文件留在本项目中。

```sh
python3 -B -m intake.service --database host.sqlite --port 8090 --peer http://127.0.0.1:8091
python3 -B -m translation.service --database translation.sqlite --port 8091 --peer http://127.0.0.1:8090
```

重复启动补齐缺失的表，保留此前合法提交、序位、首执和读者位置。启动不载入样例。两侧各自提交，监听本机环回，内部路径供两席互送原件和查正式刊出。公开路径供本机现场调用。

## HTTP 接口

所有路径接收 `POST` JSON 对象，成功返回 HTTP 200 JSON。场次、题号、答复号、刊出号、册号和回执号使用响应中的字符串。文本和请求号要求非空，保留输入原文。请求号按操作隔离，在该操作内跨场复用也会核对参数。

| 服务 | 路径 | 输入字段 | 结果 |
|---|---|---|---|
| 主持 | `/open` | `request_id`, `title`, `source_language`, `target_language` | `session` 和 `receipt_id`。语言对须不同。重领取回初次开放的首执。 |
| 主持 | `/ask` | `session_id`, `request_id`, `question` | `question` 内含题号及 `accepted_seq`，另有 `receipt_id`。 |
| 主持 | `/next` | `session_id` | `item` 为当前按受理序最早的可答题，或 `null`。领问为查看，可并行查看。 |
| 主持 | `/answer` | `session_id`, `question_id`, `turn`, `request_id`, `text` | `answer` 和 `receipt_id`。`turn` 为 1 或 2，分别对应原答和已受理澄清的续答。 |
| 译席 | `/ready` | `session_id` | `items` 为译席当前可刊的题、实际答复号和任次，可为空。 |
| 译席 | `/clarification` | `session_id`, `question_id`, `answer_id`, `request_id`, `text` | 当前实收原答的正式 `clarification` 和 `receipt_id`。 |
| 译席 | `/publish` | `session_id`, `question_id`, `answer_id`, `request_id`, `translation` | 正式条目，含 `publish_seq`、`publication_id`、`entry` 和 `receipt_id`。 |
| 主持 | `/feed` | `session_id`, `reader_id`，可选 `confirm` | `position` 和确认位置之后的 `entries`。`confirm` 填本场实际的 `publication_id`。 |
| 主持 | `/article` | `session_id`, `question_id` | 该题正式条目。未刊题返回 `not_published`。 |
| 主持 | `/close` | `session_id`, `request_id` | `pending` 或 `issued`，后者带 `booklet`。 |
| 主持 | `/booklet` | `booklet_number` 或散场 `request_id`，二选一 | `issued` 带原册，或 `not_issued` 且 `booklet` 为 `null`。 |
| 主持 | `/delivery/answer` | `session_id`, `answer_id` | 从主持库重投已提交原件，返回 `delivered` 或 `pending`。 |
| 译席 | `/delivery/clarification` | `session_id`, `question_id` | 从译席库重投正式澄清，返回 `delivered` 或 `pending`。 |

成功答复和澄清在本地提交后尝试投递。收不到对端确认时，可重投原件或同号同参重试原操作。接收方独立提交，同一原件重复投递保留原实收。合法续答先由主持席接纳澄清，再由译席按该澄清核对续答。已经成功的请求异参返回 HTTP 409 `request_conflict`。同一份成功答复、澄清或刊出只占一个业务任次。新请求的业务拒绝不占成功首执，可在补足前提后续办。

`unknown_session`、`unknown_question`、`unknown_answer` 等不存在的来源返回 HTTP 404。`intake_closed`、`wrong_source`、`no_accepted_clarification`、`awaiting_reply`、`already_answered`、`already_clarified`、`already_published` 和 `invalid_confirmation` 返回 HTTP 409。JSON 形状及非法字段返回 HTTP 400。读流查询遇到对端不可达返回 HTTP 503，位置保持原样。散场遇到对端暂不可达且有待核对原题时保留待结。

## 正常现场剧本

1. 登记员开中英场并记录场号。观众依次问签到地点和资料时间，拿到稳定的受理序和首执。
2. 主持领签到题，答「入口旁」，再领资料题答「四点发」。译席独立实收两条原答。
3. 译席请主持说明「指东厅还是西厅」，同时先刊资料题。观众跟读资料并确认那一刊出号。
4. 场务用散场原号关入口。旧题尚未完成时查无成功册，新问题被拒，原收问首执可复领。
5. 主持领到原题澄清，续答「西厅入口旁」。译席实收该续答，刊出人工译文。
6. 观众重连，从确认位置后只领到签到题。译席记录的正式条目保留原问、原答和续答三段出处。
7. 场务按原请求签册，内容依实际刊出序排列为资料题、签到题。另一个散场号可在成功查询本场时关联到同一固定册，册和首执沿用首次签发的结果。尚未成功的请求号须重试散场后才可按该号领册。空场直接出空册。

受理序和刊出序均为场内整数，各自从 1 按成功提交排序。直接刊出时出处依原题和原答排序。澄清后实际原文取自续答，出处依原题、原答和续答排序。读位置 0 表示尚未确认，显式确认必须指向本场真实条目，确认同一条或较早条目不会倒退。已受理题都具有正式刊出时方可签册。固定册读取直接取已保存正文、出处和首执。相同输入、初始状态和提交顺序可复现这些结果。

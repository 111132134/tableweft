# Tableweft

修理单要改主键，哪些表也得跟着改？打开结构图，选中 `repairs`。右边「被引用」列出验收记录和领料明细，箭头一直连到对应的列。

![维修工单的表关系](docs/preview.png)

需要 Python 3.9+，自带的 SQLite 至少为 3.37。下面会新建一个只有结构、没有业务数据的示例库。

```sh
python3 examples/repair.py repair.db
python3 tableweft.py repair.db --html repair-report.html --json > schema.json
python3 tableweft.py repair.db --check
python3 -m unittest discover
```

示例各命令都返回 0。换成自己的数据库时，指定一份已关闭的独立快照。输入无效、输出 HTML 已存在或读取失败返回 2。加 `--check` 后，若有外键找不到目标表或列，返回 1。

在浏览器打开 `repair-report.html`。输入字段名，按回车跳到第一张匹配表。勾选「只看直接关联」可以收起其余表，拖动表头可避开交叉线。窄屏可滑动画布或点「适应画布」。导出按钮下载当前可见表和已定位的外键，格式为 Mermaid flowchart。手动坐标不随文件导出。

### 读取范围

- 以 `mode=ro&immutable=1` 打开文件，只允许查询结构的 PRAGMA。遇到非空 WAL 或回滚日志就停下。请用数据库工具导出完整快照，别单独拷贝使用中的主文件。
- 只列出 main 中的普通表。跳过视图、虚拟表、影子表和 SQLite 内部表。报告含表名、字段、声明类型、主键顺序、索引和外键，不含记录、默认值或完整建表语句。索引表达式仅标记为「表达式」。
- 复合外键按声明顺序配对，省略目标列时按对端主键顺序补齐。检查只定位引用列，不核对唯一性、排序规则或实际数据。图上没有连线也可能存在应用层关联。

MIT · #deClaude

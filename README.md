# 渥堆发酵仓 · cc-teapile-lab

普洱熟茶渥堆发酵合规台（其他垂类 · 茶叶渥堆发酵）。

- 端口：**13500**
- 栈：Bottle + Waitress；多 HTML 真翻页 + 顶栏赭石茶青胶囊
- 主链：鲜叶入仓 → 渥堆批 → 翻堆 → 温湿巡检 → 水分抽检 → 发酵终点 → 出堆干仓 → 拼配封存
- 登录：`dispatcher` / `teapile`（最高权限，登录页已预填）；`observer` / `teapile`（只读）
- 禁止做成窑火/冷链扣留贯验/色牢度/矿样化验换皮

```powershell
cd claude-workspace/scripts
python _smoke_lab_access.py --dir ..\cc-teapile-lab --keep-up
```

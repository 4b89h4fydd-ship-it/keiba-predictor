# research データ

検証・研究専用の蓄積データ。**予想エンジン（oddsfree）はこの配下を一切使わない。**
目的は「数か月後に、オッズへ1つずつ足して効くかを同じ方法で検証できる」形で、
後から遡って集められない情報を今日から残すこと。

## odds_bands/ — 発走前オッズ・スナップショット（2026-12-04開始）

`odds_bands/<YYYY-MM-DD>.jsonl`、1行 = 1レース × 1バンドのスナップショット。
収集は `.github/workflows/arvexq-research-capture.yml` の odds-bands ジョブ
（開催時間帯に約2分間隔でポーリングし、バンド窓に入ったレースを1回だけ記録）。

バンド窓（発走までの残り分 m）:

| band | 窓 |
|---|---|
| 30 | 20 < m ≦ 35 |
| 10 | 7 < m ≦ 13 |
| 5 | 3.5 < m ≦ 7 |
| 2 | 0 < m ≦ 3.5 |

フィールド:

- `race`: レースID（例 `nar-2026-12-04-園田-01`）、`date` / `circuit`（中央/地方）/ `track` / `raceNumber`
- `netkeibaRaceId`: netkeiba の race_id（判明している場合）
- `band` / `targetMins`: バンド（30/10/5/2）
- `minsToOff`: 取得時点の実際の残り分（バンドとのズレはここで分かる）
- `postTime`: 発走時刻（HH:MM）、`capturedAt`: 取得時刻（JST, ISO 8601）
- `source`: オッズの出所（`NAR公式` = keiba.go.jp / `netkeiba実オッズ`）
- `sourcePublishedAt`: 出所側の発表時刻（取れた場合）
- `win`: {馬番: 単勝オッズ}、`popularity`: {馬番: 人気順位}
- `place`: {馬番: [下限, 上限]} 複勝オッズ（取れた場合のみ、それ以外は null）
- `scratched`: 出走取消・除外の馬番

取得元は本番ライブオッズと同じ検証済みフェッチャ（`workers/live_odds.mjs`）。
GitHub Actions のスケジュール間引き・ジョブ上限の都合で、バンドを取りこぼす
レースがありうる（特に発走が密集する時間帯と 2 分バンド）。欠けは
「その (race, band) の行が無い」ことで判別できる。

なお `odds_history/`（2026-12-02 に作られた発走70分以内の連続スナップショット
形式）は稼働実績がなく空。連続パスの研究が必要になったら odds_bands の
バンド間差分で代替する想定。

## combo_odds/ — 組み合わせ馬券オッズ（2026-12-04開始）

`combo_odds/<YYYY-MM-DD>.jsonl`、1行 = 1レース × 1スナップショット。
馬連と三連単のオッズを、朝のチェックポイント（08:00 / 09:00 / 12:00 JST）と
発走前バンド（30/10/5/2分前、odds_bands と同じタイミング）で保存する。
狙いは「単勝オッズに表れる前に、組み合わせ馬券へ入るお金の動き」を
後から検証できるようにすること。各行にその時点の単勝オッズと単勝人気順を
併記するので、「人気のわりにお金が動いた馬」を再現計算できる。

- `kind`: `checkpoint`（朝）/ `band`（発走前）、`label`: チェックポイントは
  `0800` / `0900` / `1200`、バンドは 30/10/5/2
- `capturedAt` / `minsToOff`: 取得時刻と発走までの残り分
- `win`: {馬番: 単勝オッズ}、`winPopularity`: {馬番: 人気順位}
- `umaren`: {`"1-2"`: オッズ} 馬連（全組み合わせ）
- `sanrentan`: {`"1-2-3"`: オッズ} 三連単（流動性のある範囲のみ：
  オッズ300以下＋最低150点、最大400点に切り詰め）
- `sanrentanTotal` / `sanrentanStored` / `sanrentanMaxOdds`:
  三連単の全組み合わせ数・保存数・保存した最大オッズ（切り詰めの明示）

取得元は中央 = netkeiba オッズ API（馬連 type=3 / 三連単 type=7）、
地方 = keiba.go.jp の券種別オッズページ。データ量の見積もりは
1レース1スナップショットで最大 約15KB、中央36レース×（朝3＋バンド4）で
1日最大 約4MB。

## training/ — 調教評価（2026-12-04開始）

`training/<YYYY-MM-DD>.jsonl`、1行 = 1頭。
日次収集済みの新聞材料（`rewrite/data/nk_forward/<日>/newspaper.json`）から抽出。

- `race`: netkeiba race_id、`circuit`: `jra` / `nar`
- `horseNo` / `name`
- `chokyo`: 短評＋評価の連結文字列（例 `好調子B`）。地方は新聞に調教表が
  無いため構造的に null（カバー率自体も研究対象なので全頭分を記録する）
- `evaluation`: 末尾の評価文字（A〜E）のみを切り出したもの

## training_oikiri/ — 追い切り表の生データ（2026-12-04開始）

`training_oikiri/<YYYY-MM-DD>.jsonl`、1行 = 1頭（中央のみ）。
収集済み材料では短評＋評価しか残らず、追い切りの時計は捨てられていたため、
新聞ページの調教表（OikiriTable）をそのまま保存する。

- `race` / `horseNo`
- `header`: 表の見出しセルの配列（列の意味はここから復元する）
- `rows`: その馬の全行のセル文字列の配列（直前・中間の追い切りが複数行）

地方の新聞ページには調教表が無いので、地方開催のみの日は空ファイルになる。

## equipment/ — 馬具（2026-12-04開始）

`equipment/<YYYY-MM-DD>.jsonl`、1行 = 1頭。出馬表（netkeiba）から取得。
同日に `<YYYY-MM-DD>.diag.json`（見出し・検出パターンの発火数などの診断）も保存。

- `race`: netkeiba race_id、`circuit`、`horseNo` / `name`
- `blinker`: ブリンカー着用の検出有無（true = 検出、false = 出馬表は読めたが検出なし）
- `menko`: メンコの検出有無
- `markers`: 発火した検出パターンの一覧（`blinker-column` / `class-blink` /
  `title-blinker` / `b-icon` / `text-blinker` など）

初ブリンカーの判定は、この蓄積と過去走の馬具を突き合わせて後から行う
（取得時点では断定しない）。

**2026-12-04 の実測で判明した制約**: netkeiba の出馬表（PC・SP 両方）は
馬具を機械可読な形で公開していない。全頭の行 HTML とアイコン class の
全数調査（同日 diag 参照）でもブリンカー相当の表示は存在しなかった。
keiba.go.jp（地方公式）にも馬具欄はない。そのため当面の行は
`blinker: false` が並ぶが、これは「着用なし」ではなく「この取得元では
公開されていない」という意味であり、diag の `patternsFired` が空である
ことがその証跡になる。取得元の候補は JRA 公式・各場公式の出走表で、
回路別に追加する場合はこの形式のまま `markers` に出所を残すこと。

補助信号として `commentGear` がある: 収集済みの厩舎コメント（中央のみ。
地方にはコメントページ自体がない）が馬具に言及している場合、その語
（ブリンカー / メンコ等）を記録する。コメントは前走の着用効果を語る
場合もあるため、当日の着用の証明ではない。言及の有無そのものが
研究材料という位置づけ。

## その他の既存データ

- `results/`: レース結果のアーカイブ（2025-01-01〜）
- `backfill/nar/`: 地方の学習用に整えた日次データ（現行エンジンの学習材料）
- `market_rows.jsonl`: 過去オッズ（市場行）
- `leaderboard.json` / `leaderboard.md`: 方式比較の記録

## horse_news/ — 各馬最新情報の文章（2026-12-05開始予定）

`horse_news/<YYYY-MM-DD>.jsonl`、1行 = 1頭 × 1バンド（中央のみ）。
netkeiba の各馬コメントページ（race.sp.netkeiba.com/?pid=comment、
Stable_Comment 表）を、発走30分前と10分前の窓で保存する。前日に保存
される厩舎コメント（nk_forward の stable-comments）と違い、当日時点の
文章を残すのが目的。予想には使わない。収集は
`.github/workflows/arvexq-horse-news.yml`（土日 09:25 / 12:30 JST 開始、
通過ごとにコミット）→ `scripts/arvexq_horse_news_capture.py`。

- `band` / `targetMins`: 30 / 10、`minsToOff`: 取得時点の残り分
- `race` / `netkeibaRaceId` / `track` / `raceNumber`
- `horseNo` / `name` / `text`: コメント本文
- コメント表が無いレース×バンドは `{"kind": "no-comments"}` 行で記録
  （取りこぼしと区別するため）

## candidate_tracking/ — 候補 A・B の日次追跡（2026-12-04開始）

オッズの読み違え候補 A（直前に売れた馬）・B（休み明け60日+＆馬体重
+10kg+）の該当馬を毎日記録し、実勝÷期待と単勝・複勝回収率を貯める。
判定は 12/9 途中経過・12/20 最終。詳細は
`candidate_tracking/README.md` と `candidate_tracking/exploration-2026-12-04.md`。

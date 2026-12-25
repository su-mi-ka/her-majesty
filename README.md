# Her Majesty

寝込んだ人の代わりに、ブラウザの操作・PC の画面の操作・ダウンロードをこなす、一つの道具です。
道具は一つ（`her_majesty`）で、引数の `mode` で二つの真逆のやり方を切り替えます。二つとも同じ結果を目指します。

One tool for an agent that does browser, desktop-screen and download chores on behalf of a person who is laid up in bed.
`mode="slow"` sees the screen and moves like a person; `mode="fast"` runs a whole script in one turn and returns every result at once;
`mode="both"` runs the same script both ways and checks that they arrived at the same result.

| mode | どう動くか | 何で探すか | 何で効いたと言うか |
|---|---|---|---|
| `slow` | 画面を撮って字を読み、見つけた所へ人の速さで手を運ぶ。一字ずつ打つ | 目（RapidOCR）・小さな絵（OpenCV） | 前後の絵の差（計器）・目で読み戻した字 |
| `fast` | 台本を一ターンで流し切り、結果をまとめて返す | DOM（ロール・placeholder・ラベル・字・CSS）・UIA・HTTP | 書いた値の読み戻し・DOM や UIA の字・届いたファイルの指紋 |
| `both` | 同じ台本を両方で走らせる | | 全体の状態・ファイルの指紋・確かめの成否が同じか |

遅いやり方は、画面に見えている物しか押せません（CSS や隠れた要素には触れない）。
人と同じように、見つからなければ間を置いて見直し、それでも無ければ下へ送ってから探します。
手は三次ベジェ曲線で運び、速さは最小躍度（出だしと着く手前が遅い）、かかる時間は Fitts の法則で決めます。
`pace` は時間の倍率で、1.0 が人の速さ、0.02 なら同じ形のまま 50 倍速く動きます。`seed` を渡すと同じ動きを繰り返せます。

## 使い方

```python
from her_majesty import her_majesty

task = {
    "start": "https://example.com/form",
    "steps": [
        {"do": "type", "into": {"text": "お名前"}, "text": "ふたり"},
        {"do": "click", "text": "送信する", "expect": "受け付けました"},
        {"do": "download", "text": "控えをダウンロード"},
    ],
}
print(her_majesty(task, mode="fast"))     # 一ターンで流す
print(her_majesty(task, mode="slow"))     # 見て、人の速さで
print(her_majesty(task, mode="both"))     # 両方で走らせて比べる
```

```bash
pip install -e ".[all]"
python -m playwright install chromium
her-majesty examples/form_and_download.json --mode slow --headed
her-majesty '{"steps":["read https://x.com/someone/status/1"]}'
```

MCP の口（標準入出力・依存なし）は `python -m her_majesty.mcp` です。道具は `her_majesty` の一つだけで、
引数は `task`・`mode`・`surface`・`options` です。

台本が無くても、遅いやり方に目的（`goal`）と決める者（`decider`）を渡せば、一手ずつ見て決めて動きます。
決める者は、関数・外のコマンド（観たものを JSON で標準入力に受け、一手を JSON で返す）・`"claude"`
（Claude Code の `claude -p` に、撮った絵の道と読めた字を渡す）のどれでも構いません。
画面が前と同じで、前の手が「待つ」だった時は、決める者に訊かずにもう少し待ちます（予測どおりの知覚では器を起こさない）。

## 実行前に複数の台本を点検する · Svar preflight

**送信ボタンを押す前に、手順の抜けや埋まっていない変数を探せます。**
新しい `her-majesty-preflight` は [preflight.svar](her_majesty/preflight.svar) を実行します。
台本の解析だけを行い、ブラウザやアプリを起動せず、入力、通信、ダウンロードも行いません。
通常の `her-majesty` と MCP は今までどおり単独で使えます。

Install [Svar](https://github.com/su-mi-ka/Svar) and put its `bin` directory on `PATH`
(tested with 0.24.3, native Windows uses `svar.exe`). Run this from the checkout:

```bash
python -m pip install -e .
her-majesty-preflight examples/form_and_download.json examples/x_post.json
# Run the same workflow directly
svar --no-auto her_majesty/preflight.svar examples/*.json
```

一行ずつ書いた `.hm` と JSON を一緒に渡せます。例えば `read https://example.org/{{id}}`
という台本には、`{"id": "123"}` と書いたファイルを `--params-file` で渡します。
全台本の既定値を上書きします。直接 Svar を呼ぶ時は `HER_MAJESTY_PARAMS_FILE` にそのファイルの道を入れます。
引数にはファイル名だけを渡してください。Svar は再開用に引数を保存します。
台本の本文・入力値・セッション名は点検結果に含めません。

| 読む場所 | 意味 |
|---|---|
| `inspect.out` | 台本ごとに一行の JSON。入力順で、`index` は 0 始まり。成功時は面、手数（start を含む）、確かめとダウンロードの件数 |
| `inspect.items` | Svar が数えた並列処理の成功・失敗件数 |
| `summary` という行の `out` | 例 `{"total":3,"ok":2,"err":1,"failed":[1]}` なら、2 件目の台本を見直す |

For agents, parse stdout as Svar JSONL. Find the row with `name == "inspect"` and parse each
line of its `out` as JSON. Svar runs `?|*` on numeric positions in parallel. The final
unconditional pipe collects failures too. The CLI keeps the full rows even when Svar's
interactive output would be abbreviated. Exit 0 means all input files passed static checks.
The preflight never starts a task.

失敗時の `reason` は `missing_param`（穴埋め不足）、`invalid_step`（`step` は台本の
steps の 0 始まりの番号）、`invalid_session`、`invalid_surface`、`not_file` などです。
手順も開始頁もない目的だけの台本には `needs_decider` を返します。
この点検で、実際の画面の有無、ログイン状態、操作の成否までは分かりません。
一つでも不備があれば終了 1。並列数は `SVAR_PAR`、件数上限は `SVAR_EACH_MAX`（既定 256）です。
`--plan` は Svar の依存関係だけを表示し、台本の点検は行いません。
台本を直したら、新しい実行で点検し直してください。

## 台本

一手は `{"do": …}` か短い文字です。

| do | 欄 | 短い文字 |
|---|---|---|
| `open` | `url`（ブラウザ・http）／`app`・`window`（画面） | `open https://…` |
| `click` | 的（下）・`double` | `click 送信する` |
| `type` | `text`・`into`（的）・`enter` | `type ふたり` |
| `press` | `key`（Enter・Tab・Escape・ArrowDown …） | `press Enter` |
| `scroll` | `dy` | `scroll 400` |
| `wait` | `seconds`／`until`（この字が出るまで） | `wait 2` |
| `read` | `url`（X のポストか頁を読む）／`main`（頁の本文だけ） | `read https://…` |
| `download` | `url`・`via`・`sha256`／的（押して届くのを待つ） | `download https://…` |
| `expect` | `text`・`absent`・`timeout` | `expect 受け付けました` |
| `shot`・`done`・`give_up` | `path`／`answer`／`why` | |

的は `text`（見えている字）・`image`（小さな絵）・`css`（速いやり方のブラウザだけ）・`name`（ARIA・UIA の名前）・
`xy`（絵の上の点）のどれかで、`nth`・`dx`・`dy` を添えられます。どの手にも `expect` と `optional` を付けられます。
通らなかった手（`optional` でない）の後ろは走らせません（`skipped`）。

`via` は取り方です: `urllib`（既定・依存なし）・`curl`・`wget`（機体のコマンド。Windows に wget が無ければ WSL の wget）・
`curl_cffi`（ブラウザの TLS の顔で取る）・`scrapling`（壁のある頁を読む）・
`media`（yt-dlp で動画や音の本体を落とす。その頁の規約が許す物だけに使ってください）。
途中で切れたダウンロードは、`urllib`・`curl`・`wget` なら手元の `.part` の後ろへ続きから足します。
X（Twitter）のポストの道を `read` に渡すと、ログインの要らない fxtwitter の口で、本文・書き手・日時・絵と動画の道を返します。

## 面と手

- `surface="browser"` … 自分専用のブラウザを開きます。`engine` は `playwright`（既定・Chromium）・`patchright`・`camoufox`。
  `headed=True` で窓を出します。`cdp` で、自分で `--remote-debugging-port` を付けて起こしたブラウザへ繋げます。
  人のブラウザのプロファイルには触りません（`profile` を渡した時だけ、その置き場を使います）。
- `surface="desktop"`（Windows）… `window`（題の正規表現）か `hwnd` の窓を一つ相手にします。渡さなければ画面全体です。
  窓は PrintWindow で撮るので、前に出ていない窓・画面の外に置いた窓も見えます。
  - `hand="post"`（既定）… 窓へ直に PostMessage を送ります。人のマウスの席を一ミリも動かしません。
    押す点の下の子窓を幾何で辿るので、画面の外の窓にも届きます。生入力を読む窓（ゲーム等）には届きません。
  - `hand="touch"` … 合成タッチ（[fio-synthetic-touch](https://github.com/su-mi-ka/fio-synthetic-touch)）。人のマウスとは別の装置の接点です。
  - `hand="seat"` … SendInput（人と同じポインタ）。`allow_seat=True` の時だけ使え、終わったらポインタを元の位置へ戻します。
  - 速いやり方は UIA（pywinauto）で、名前と値から部品を引いて Invoke と Value で押す・書きます。
- `surface="http"` … 画面を使わずに取ります。url だけのダウンロードと読みは、どちらのやり方でもここを通ります。

## 返り

一手ごとに `state`（`ok`／`err`／`unknown`／`skipped`）・`sent`・`effect`・`kind`・`detail` を返します。

- 送った ≠ 効いた。押しただけで画面が変わらず、確かめ（`expect`）も無ければ `unknown`（送ったまで）です。
- `effect` は、効いたと言える訳です: `changed`（前後の絵が変わった）・`readback`（書いた値を読み戻せた）・
  `seen`（打った字が画面に見えた）・`file`（ファイルが届いた）・`unchanged`・`unknown`・`unmeasured`。
- `kind` は通らなかった訳です: `input`・`not_found`・`timeout`・`blocked`・`mismatch`・`environment`・`internal`。
- コマンドの終了コードは `ok`＝0・`err`＝1・`unknown`＝3 です（[Svar](https://github.com/su-mi-ka/Svar) と同じ）。

## 守っていること

- 人のマウスの席は、既定では動かしません。柵（テスト）は、席を借りる口を呼んだらその場で落ちます。
- 決める者には、パスワード・認証コード・支払いの欄に書かせません（`give_up` で人に返させます）。
- ダウンロードに `sha256` を渡すと指紋を照らし、合わなければ `mismatch` で止めます（ファイルは残します）。

## 使っている物

| 何に | 何を |
|---|---|
| ブラウザ | Playwright・patchright・camoufox |
| 目 | RapidOCR（PP-OCRv6）・OpenCV（絵で探す）・Pillow（計器） |
| 画面の手 | ctypes の Win32（PrintWindow・ChildWindowFromPointEx・PostMessage・SendInput）・pywinauto（UIA）・mss・fio-synthetic-touch |
| 取得 | urllib・curl・wget・curl_cffi・scrapling・trafilatura・yt-dlp・fxtwitter の口 |
| 柵 | pytest・[Svar](https://github.com/su-mi-ka/Svar)（並べて回す・壊した写しを `plan \| svar()` の展開で走らせる）・[rye-fences](https://github.com/su-mi-ka/rye-fences) |

「送った ≠ 効いた」「判定は計器で、語りはその後」「予測どおりの知覚では器を起こさない」という考え方は、
自律エージェント「フィオ」の手（仮想カーソル）・計器・予測の門（[fio-predictive-gate](https://github.com/su-mi-ka/fio-predictive-gate)）から持ってきました。

## 確かめ

```bash
HER_MAJESTY_PY=python svar check.svar     # 柵を三つの組に分けて並べて回す
HER_MAJESTY_PY=python svar mutate.svar    # 本体を一か所ずつ壊して、柵が赤くなるかを測る
```

2026-12-17、Windows 11（build 26200）・Python 3.13 で測った数です。

- 柵 38 本が通りました。部品・偽の画面・HTTP（curl を含む）・CLI・MCP・rye-fences で 30 本、本物の Chromium（窓を出さない）と
  本物の目で 4 本、画面の外に置いた本物の Win32 の窓で 4 本です。ブラウザの柵では、同じ台本を両方のやり方で走らせ、
  届いたファイルの指紋まで一致しました。
- 壊した写しは 23 通りで、全部を柵が赤にして捕まえました。途中で二つすり抜けたので（手の速さを一定にする壊し方と、
  curl に続きから取らせない壊し方）、柵の方を締め直しました。
- 柵の外で一度ずつ回した物: `engine="patchright"` と `engine="camoufox"` で、速いやり方と遅いやり方が同じファイル（同じ指紋）に着きました。
  台本なしで目的だけを渡し、決める者を `claude:haiku` にした遅いやり方が、欄を見つけて打ち、送信して確かめてから `done` で終えました（54 秒）。
  `via="wget"`（Windows から WSL の wget）で外の小さな頁を落とせました。

## まだ確かめていない所

- macOS と Linux（ブラウザと HTTP の面は動くつもりで書いていますが、走らせていません。画面の面は Windows だけです）
- `hand="touch"` と `hand="seat"`（柵は席を動かさないので、本物の席では回していません）
- `cdp`・`profile`・`via="scrapling"`・`via="curl_cffi"`・`via="media"`（yt-dlp）・X のポストの読み（柵は口を偽物に差し替えています）を、
  本物の外の頁では回していません
- 生入力を読む窓、DPI の違うモニターをまたぐ窓

## License

MIT

# モデルの比較

English: [MODELS.md](MODELS.md)

yomiage-tagvoice で使えるモデル名を、全部並べて比べます。Fish Audio のモデル（クラウドで作る）と、Irodori のモデル（この PC の中で作る。Windows では GPU の Irodori-TTS、macOS では CPU の irodori-cpu）があります。それぞれの準備のしかたは [README](../README.ja.md) にあります。

## どれを使うか

| したいこと | 使うもの | 理由 |
|---|---|---|
| 同じ GPU でゲームをしながら喋らせたい | `irodori-mf-int8` を常駐 | VRAM が 5〜6GiB ではなく約3.20GiB で済み、1文 0.38秒 |
| Irodori-TTS でいちばん良い音がほしい | `irodori` | 元モデルを40ステップで動かす。いちばん遅い（1文 1.14秒） |
| とにかく早く返してほしい | `irodori-pdd2` か `irodori-pdd4` | 常駐後は1文 0.30秒と 0.36秒。VRAM は 5〜6GiB 要る |
| 第三者のチェックポイントを使わずに VRAM を減らしたい | `irodori-int8` | 公式の int8 版。3.20GiB。ただし40ステップなので1文 1.38秒 |
| Mac で使いたい | `irodori-mf-int8` を常駐。声のファイルも選ぶ | irodori-cpu が CPU で作る。1文 0.65〜0.70秒、メモリは約1.80GiB。[macOS](#macosirodori-cpu) を参照 |
| Mac で、短い文をとにかく早く返してほしい | `irodori-pdd2` | 1文 0.55〜0.57秒。irodori-cpu の README には、自然さが少し落ちるとある |
| GPU が無い・準備をしたくない・英語などほかの言語 | Fish Audio（`drama-3`、`s3-pro-free` など） | この PC では何も動かさない。ネットワークと API キーが要り、有料のモデルは料金が掛かる |

上の4行は、Windows と CUDA の GPU の場合です。Mac では、同じ名前で別のモデルが動き、どれもメモリは 1.8GiB ほどなので、選ぶ基準は速さだけです。まず `irodori-mf-int8` を使ってください。`irodori` と `irodori-int8`（Mac では同じモデルで、1文 4.41〜4.69秒）は、元モデルで作りたいときだけにします。

Irodori-TTS のモデル全部に共通の決まり（ロードの秒数は Windows のものです。macOS では起動は 0.94〜1.04秒で、使うのは VRAM ではなくメモリです）:

- **VRAM に載るモデルは、いつでも1つだけです。** 別の Irodori-TTS のモデルのメッセージが来たら、まず今のものを降ろし、そのプロセスが消えたのを確かめてから次を載せます。切り替えるたびにロード（12.05〜17.33秒）が掛かるので、メッセージごとに混ぜるより、普段使いの1つを決めるのが向いています。
- **起動時には何も載せません。** Irodori-TTS の最初のメッセージでロードするので、その1件はロードの分だけ長く掛かります。
- **「常駐時間」**（画面の「Irodori-TTS」の欄。`settings.json` の `irodori_keep_min`）で、最後の生成から何分 VRAM に載せておくかを決めます: 常駐しない／5分／10分／30分／60分／ずっと。既定は10分です。「常駐しない」は1件ごとに VRAM を空けますが、毎回ロードの時間が掛かります。
- **「解放」**を押すと、今すぐ降ろします。ゲームを始める直前などに使います。次の Irodori-TTS のメッセージで、またロードします。
- Fish Audio のモデルは VRAM を使わないので、上の決まりは関係ありません。

## Irodori-TTS のモデル（この PC の中で作る・Windows）

| モデル名 | 生成方式 | 常駐 VRAM | 初回ロード | 生成時間 | 品質の傾向 | 感情表現・style caption | 公式か第三者か | 向いている用途 |
|---|---|---|---|---|---|---|---|---|
| `irodori` | 元モデル、40ステップ、BF16 | 5.79GiB | 17.01秒 | 1.14秒 | 5つの中でいちばん良いはず（ステップも精度も削っていない） | caption にいちばん素直に従うはず（毎ステップ、caption をガイダンスとして効かせる） | 公式（[Aratako/Irodori-TTS-v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)） | 品質優先。気持ちを込めたい台詞 |
| `irodori-pdd4` | 蒸留（PDD）、4ステップ、BF16 | 5.79GiB | 16.83秒 | 0.36秒 | 元モデルに近いが、蒸留の分だけ落ちるはず | caption を受け取る。どのくらい従うかは未評価 | DeNA（[dena-ai/Irodori-TTS-v5-Small-PDD-4step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-4step)）。Irodori-TTS の作者のものではない | VRAM に余裕があるときの即応 |
| `irodori-pdd2` | 蒸留（PDD）、2ステップ、BF16 | 5.21GiB | 17.33秒 | 0.30秒 | `irodori-pdd4` より少し落ちるはず（ステップが少ない） | caption を受け取る。どのくらい従うかは未評価 | DeNA（[dena-ai/Irodori-TTS-v5-Small-PDD-2step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-2step)）。Irodori-TTS の作者のものではない | いちばん早く返したいとき |
| `irodori-int8` | 元モデル、40ステップ、重みは int8（ほかの層は BF16） | 3.20GiB | 13.81秒 | 1.38秒 | `irodori` に近いが、量子化の分だけ落ちるはず | `irodori` と同じ仕組み | 公式（[Aratako/Irodori-TTS-v5-Small-Quantized](https://huggingface.co/Aratako/Irodori-TTS-v5-Small-Quantized) の `int8-weight-only`） | 速さは要らず、VRAM を減らしたいとき |
| `irodori-mf-int8` | MeanFlow、4ステップ、重みは int8（ほかの層は BF16） | 3.20GiB | 12.05秒 | 0.38秒 | 元モデルより落ちるはず（蒸留と量子化の両方） | caption を受け取るが、ガイダンスが重みに焼き込まれているので、効きは弱いかもしれない。未評価 | **第三者**（[awepo/Irodori-TTS-v5-Small-MF-Quantized](https://huggingface.co/awepo/Irodori-TTS-v5-Small-MF-Quantized) の `int8-weight-only`、MIT ライセンス）。Irodori-TTS の作者が公開したものではない | ゲームと並べる普段使い。VRAM が少なく、速い |

### 計測環境

上の表の数字は、次の PC 1台で、2026-12-19 に測りました。版は、測ったのと同じ日にその PC で確かめたものです。

| 項目 | 内容 |
|---|---|
| GPU | NVIDIA GeForce RTX 4070 Ti SUPER、VRAM 16GB（`nvidia-smi` の表示は 16376MiB）、ドライバー 621.14 |
| OS | Windows 11 Pro 26H2（ビルド 26300.10251）、64ビット |
| CPU | AMD Ryzen 7 9800X3D（8コア・16スレッド） |
| メモリ | 32GB（DDR5-5600、16GB×2） |
| Python | 3.12.8（Irodori-TTS の仮想環境のもの） |
| PyTorch | 2.10.0+cu128（CUDA 12.8、cuDNN 9.10.2） |
| 同じ仮想環境のライブラリ | torchaudio 2.10.0+cu128、torchao 0.16.0、transformers 5.12.1、peft 0.20.0、safetensors 0.7.0、dacvae 1.0.0、numpy 2.3.5 |
| Irodori-TTS | [Aratako/Irodori-TTS](https://github.com/Aratako/Irodori-TTS) のコミット `aeff593` |
| アプリ | yomiage-tagvoice 0.11.0 をそのまま使用。Irodori-TTS のモデルはどれも、モデルもコーデックも BF16、CUDA で動かします |

計測条件のまとめ:

- 文は、45文字の日本語の1文（音声は8.76秒）。
- 生成時間は、モデルが常駐している状態で5回作ったときの中央値。
- ロードの前に使われていた VRAM（ベースライン）は約2.60GiB。
- 初回ロードは、Python の起動と PyTorch の読み込みを含む。
- 最初の計測は、アプリ自身の Irodori-TTS のプロセスが VRAM に載ったままで、計測と競合していたので、破棄しました。表の数字は、それを解放してから測り直したものです。
- 数字は、小数点以下2桁で示します。

### 数字の測り方

- **ほかに何も載っていない状態**: アプリ自身が持っていた Irodori-TTS のモデルは、測る前に解放し、測っている間も未ロードのままでした（前後で確かめています）。解放する前に測った最初の結果は、競合していたので使っていません。ほかに GPU を使う Python のプロセスはありません。ロードの前に使われていた VRAM は約2.60GiB（デスクトップとほかのプログラムの分）です。モデルは1つずつ順に測り、2つ同時には載せていません。
- **文**: 45文字の日本語の1文（音声は8.76秒）。参照音声あり、style caption はタグなしのもの。
- **常駐 VRAM**: GPU 全体の使用量（`nvidia-smi`）が、ロードの前から1回目の生成の後までに増えた分。コーデック、テキストと caption のエンコーダ、PyTorch が確保したままにする分を含みます。同じモデルでも測るたびに最大で約0.60GiB 動きました（`irodori-pdd4` は 5.62・5.79・6.38GiB、`irodori-pdd2` は 5.21・5.79GiB）。その程度の差は誤差と見てください。ずっと長い文章では、もう少し増えます。
- **初回ロード**: モデルのプロセスを起こしてから、モデルが使えるようになるまで。Python の起動と PyTorch の読み込みを含みます。モデルのファイルは取得済みの状態です。それぞれのモデルを初めて使うときは、このほかに Hugging Face からの取得があります。
- **生成時間**: モデルが載っている状態で同じ文を5回作ったときの中央値。アプリが測った時間で、推論プロセスへの依頼・合成・wav の書き出しを含みます。ロード直後の1回目だけは、約1秒長く掛かります。履歴の「所要時間」の列はもっと長く出ます。キューで待った時間、ロードがあればその時間、音声の変換も数えるためです。
- **品質と感情表現の欄は見込みで、測った結果ではありません。** それぞれのモデルの作り（ステップ数・蒸留・量子化）から書いたものです。この表のために音を聞き比べてはいません。決める前に、自分の耳で聞いてください。
- 選べないので測っていないもの: 量子化していない MeanFlow 版（Aratako/Irodori-TTS-v5-Small-MF）。推定ですが、VRAM はほかの BF16 のモデルと同じくらい（5〜6GiB）、速さは `irodori-mf-int8` と同じくらいのはずです。

## macOS（irodori-cpu）

Mac では、Irodori の5つのモデル名を、GPU の Irodori-TTS ではなく、CPU で動く [irodori-cpu](https://github.com/nyosegawa/irodori-cpu) で作ります。送り手の側を変えなくて済むように名前は同じままで、名前の裏で動くものが違います。準備のしかたは [README](../README.ja.md#macos-では-irodori-cpu-を使います) にあります。

| モデル名 | irodori-cpu のモデル | 生成方式 | 常駐中のメモリ | 起動 | 生成時間 | 品質の傾向 | 感情表現・instructions | 向いている用途 |
|---|---|---|---|---|---|---|---|---|
| `irodori-mf-int8` | `irodori-tts-v5-mf` | MeanFlow、int8 | 1.80GiB | 1.04秒 | 0.65〜0.70秒 | ここでは未評価。irodori-cpu の README が、ふだん使うものとして挙げているモデル | instructions を受け取る。どのくらい従うかは未評価 | Mac での普段使い |
| `irodori-pdd4` | `irodori-tts-v5-pdd4` | 蒸留（PDD）、4ステップ、int8 | 1.82GiB | 0.94秒 | 0.66〜0.70秒 | ここでは未評価 | instructions を受け取る。未評価 | `irodori-mf-int8` と同じ速さの、もう1つの選択肢 |
| `irodori-pdd2` | `irodori-tts-v5-pdd2` | 蒸留（PDD）、2ステップ、int8 | 1.81GiB | 0.95秒 | 0.55〜0.57秒 | ここでは未評価。irodori-cpu の README には、ほかより自然さが少し落ちるとある | instructions を受け取る。未評価 | とにかく早く返してほしい、短い文 |
| `irodori` | `irodori-tts-v5` | v5-Small（元モデル）、int8 | 1.85GiB | 0.96秒 | 4.41〜4.69秒 | ここでは未評価。ステップを削っていない元モデル | instructions を受け取る。未評価 | 待てるときに、元モデルで作りたい |
| `irodori-int8` | `irodori-tts-v5` | `irodori` と同じ | 1.85GiB | 0.96秒 | 4.41〜4.69秒 | `irodori` と同じ | `irodori` と同じ | 独自の使い道は無い。Windows で使っている名前が、Mac でもそのまま通るようにするためのもの |

名前の対応と、2つが同じものになる理由:

- irodori-cpu のモデルは4つ（v5-Small、MeanFlow、PDD の4ステップと2ステップ）で、どれも既定では int8 で計算します。読むのは専用のモデルファイル（GGUF、Q8_0）で、Windows の経路が読むチェックポイントではありません。
- そのため、Windows で `irodori` と `irodori-int8` を分けている量子化の違いが、ここにはありません。どちらも `irodori-tts-v5` で動きます。使うなら `irodori` にしてください。
- `irodori-mf-int8` は、MeanFlow 版の `irodori-tts-v5-mf` で動きます。Mac では、Windows の表にある第三者のチェックポイントは使いません。
- 別の名前に切り替えると、irodori-cpu を起動し直します（0.94〜1.04秒）。`irodori` と `irodori-int8` の間でも同じです。

載るモデルが1つだけであること、起動時には何も載せないこと、「常駐時間」と「解放」は、Windows と同じです。空くのは VRAM ではなく、メモリ（1.8GiB ほど）です。

### 計測環境（macOS）

| 項目 | 値 |
|---|---|
| Mac | MacBook Air、Apple M5、メモリ 24GB |
| OS | macOS 27.2 |
| irodori-cpu | v0.2.0。設定は既定のまま（int8） |
| モデルファイル | GGUF、Q8_0（irodori-cpu が名前で取ってくるもの） |
| 計測日 | 2026-12-19 |

計測条件のまとめ:

- 文は、45文字の日本語の1文（音声は9.32秒）。
- 生成時間は、`irodori-cpu serve` にモデルが載っている状態（アプリが使うのと同じ形）で測ったときの幅。
- メモリは、モデルを載せた irodori-cpu のプロセスの常駐サイズ（RSS）。
- 起動は、モデルファイルが手元にある状態で `irodori-cpu serve` が立ち上がるまでの時間で、0.94〜1.04秒です。モデルを初めて使うときは、ダウンロードも入ります。
- **irodori-cpu だけで測った値で、アプリを通した値ではありません。** アプリの履歴の「所要時間」はこれより長くなります（キューで待った時間、起動した場合はその時間、音声の変換も含むため）。アプリを通した値は、同じ Mac で 2026-12-19 に1回ずつ見たものがあります。`irodori-mf-int8` はロード 0.93秒・生成 0.59秒（履歴の所要時間 1.65秒）、載っている状態での2件目は生成 0.43秒（同 0.83秒）、`irodori-pdd2` に切り替えるとロード 0.55秒・生成 0.40秒（同 1.14秒）でした。文は上の表のものとは別で、回数も1回ずつなので、表の数字とは比べられません。
- 品質と感情表現の列は、耳で比べたものではありません。傾向を書いているところは、irodori-cpu の README に書かれている内容です。
- **アプリが「状態」の後ろに出す大きさ**は、ここの「メモリ」と同じ RSS を、アプリが `ps` で測ったものです。Windows では測り方が違い、推論プロセスの PyTorch が確保している VRAM だけを出すので、Windows の表の「常駐 VRAM」（`nvidia-smi` で見た増え方）より、いくらか小さくなります。
- Windows の表とは、そのままは比べられません。Windows の文は音声が8.76秒で、数字は5回の中央値です。
- 数字は、小数点以下2桁で示します。

### 参考: Windows の PC で、WSL2 を通して irodori-cpu を動かした場合

**アプリは、この経路を使いません。** irodori-cpu には Windows のネイティブ版が無いので、Windows で動かすには WSL が要ります（Linux 版として動きます）。アプリの Windows での Irodori の経路は、今までどおり CUDA の GPU の Irodori-TTS です。アプリが WSL の中の irodori-cpu を起こしたり、そこへ送ったりすることはありません。ここの数字は、同じランタイムがデスクトップの CPU でどう動くかを示すための記録です。

| irodori-cpu のモデル | 起動 | 生成時間 | メモリ（RSS） |
|---|---|---|---|
| `irodori-tts-v5-mf` | 1.29秒 | 0.67〜0.86秒 | 0.87GiB |
| `irodori-tts-v5-pdd4` | 1.11秒 | 0.70〜0.82秒 | 0.89GiB |
| `irodori-tts-v5-pdd2` | 1.12秒 | 0.48〜0.57秒 | 0.88GiB |
| `irodori-tts-v5` | 1.16秒 | 5.45〜6.18秒 | 0.91GiB |

- AMD Ryzen 7 9800X3D、Windows の WSL2 の Ubuntu で、45文字・音声が10.08秒になる1文を測ったものです。
- irodori-cpu だけで測った値です。Mac の表（音声が9.32秒の文）や CUDA の表とは、そのままは比べられません。
- 数字は、小数点以下2桁で示します。

## Fish Audio のモデル（クラウドで作る）

| モデル名 | 生成方式 | 常駐 VRAM | 初回ロード | 生成時間 | 品質の傾向 | 感情表現・演技タグ | 公式か第三者か | 向いている用途 |
|---|---|---|---|---|---|---|---|---|
| `drama-3` | クラウドの API | なし | なし | 1.15秒（58件の中央値） | ここでは未評価 | `[明るく]` のような演技タグに従う。タグは効かせたい場所に書く | Fish Audio（公式のサービス、有料） | 感情タグを付けた台詞 |
| `s3-pro` | クラウドの API | なし | なし | 未計測（2件だけ） | ここでは未評価 | モデルによる。Fish Audio の文書を参照 | Fish Audio（公式のサービス、有料） | ふだんの読み上げ |
| `s2.1-pro` | クラウドの API | なし | なし | 未計測（2件だけ） | ここでは未評価 | モデルによる。Fish Audio の文書を参照 | Fish Audio（公式のサービス、有料） | ふだんの読み上げ |
| `s3-pro-free` | クラウドの API | なし | なし | 2.30秒（655件の中央値） | ここでは未評価 | モデルによる。Fish Audio の文書を参照 | Fish Audio（公式のサービス、無料枠） | 料金を掛けない普段使い |
| `s2.1-pro-free` | クラウドの API | なし | なし | 未計測（2件だけ） | ここでは未評価 | モデルによる。Fish Audio の文書を参照 | Fish Audio（公式のサービス、無料枠） | 料金を掛けない普段使い |

- この生成時間は、**Irodori-TTS の表とは比べられません。** 1つの設置先が 2026-12-12 から 2026-12-19 までにたまたま送った要求（長さはまちまち。その回線で）の中央値で、8.76秒の文を測ったものではありません。要求の8割は、`drama-3` で 0.50〜2.50秒、`s3-pro-free` で 1.00〜5.44秒に収まっていました。実際の時間は、回線と Fish Audio の混み具合で変わります。
- モデルの名前・料金・できることは Fish Audio が決めていて、変わります。[Fish Audio の文書](https://docs.fish.audio/)を確かめてください。「モデル」の欄にほかの名前を書くと、そのまま Fish Audio に送ります。
- Fish Audio では、声は `reference_id` で、演技タグは1文字も削らずに渡します。Irodori-TTS では、声は参照音声のファイルで、タグはメッセージ全体に対する1つの style caption になります（[詳しく](../README.ja.md#irodori-tts-での声と演技タグ)）。
- メッセージの本文は Fish Audio に送られます。Irodori-TTS のモデルでは、この PC の外に出ません。

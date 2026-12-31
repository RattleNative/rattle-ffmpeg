# 上傳完成後的影片預覽

## Rattle 原生 HLS 與 FFmpeg 同工作比較

在 c57822f 基礎上新增原生封裝器。兩邊都從同一份完整 MP4 複製 H.264 和 AAC，產生兩秒 fMP4 EVENT HLS，使用同一個 Chromium 和 hls.js 播放。每組交替執行十輪，以下取中位數。首段計時包含 CLI 啟動，每 0.2 ms 輪詢清單與首段。CPU 計至整份清單完成。兩條路徑皆在本機快取下測試。

| 片長 | 程式 | 首段與清單可讀 | 瀏覽器首幀 | 整支封裝 CPU 秒 |
|---|---|---:|---:|---:|
| 30 秒 | FFmpeg | 36.91 ms | 100.04 ms | 0.05754 |
| 30 秒 | Rattle | 1.59 ms | 59.14 ms | 0.00831 |
| 300 秒 | FFmpeg | 37.58 ms | 98.12 ms | 0.18827 |
| 300 秒 | Rattle | 2.41 ms | 61.47 ms | 0.06962 |

[30 秒原始紀錄](hls-30.csv) · [300 秒原始紀錄](hls-300.csv)

長片首段約提早 35 ms，瀏覽器首幀時間下降約 37%，整支封裝 CPU 下降約 63%。Rattle 多寫約 0.08% 的資料，兩邊的封裝表格並不相同。CLI 啟動差異會影響首段時間，不能據此推算常駐服務、轉碼或雲端帳單的加速倍數。Rattle 仍需先讀完整 sample index。

重跑這組測試只需要已編譯的 rffmpeg、FFmpeg、uv、支援 H.264 的 Chromium 與 hls.js 1.7.4。

```sh
uv run tests/preview_bench.py /path/to/hls.js/dist/hls.min.js --hls > hls-30.csv
uv run tests/preview_bench.py /path/to/hls.js/dist/hls.min.js --hls --long > hls-300.csv
```

## 首幀時間戳複測

新版腳本用 `requestVideoFrameCallback` 回傳的 `metadata.mediaTime` 記錄 `position_s`，用來檢查第一個顯示畫格在影片中的位置。舊 CSV 使用回呼當下的播放時鐘 `currentTime`，兩者的數值不能直接比較。`first_s` 仍是從啟動工作到瀏覽器回報首幀的經過時間。

[30 秒影片複測紀錄](hls-30-media-time.csv) 中，FFmpeg 和 Rattle 各跑十輪，首幀的媒體時間都是 0.06667 秒。首幀等待時間中位數分別為 96.15 ms 和 62.13 ms。EVENT 測試允許首段發布花費 60 秒，發布後允許封裝工作再執行 300 秒，逾時會終止並回收子程序。

## 最佳化後的瀏覽器複測

用 3892de0 再跑相同的 300 秒素材，兩個程式各十輪。[原始紀錄](hls-300-optimized.csv) 的中位數如下。

| 程式 | 首段與清單可讀 | 瀏覽器首幀 | 整支封裝 CPU 秒 |
|---|---:|---:|---:|
| FFmpeg | 38.23 ms | 97.16 ms | 0.19145 |
| Rattle | 1.59 ms | 64.87 ms | 0.07267 |

此輪 Rattle 比 FFmpeg 少用約 62% 封裝 CPU。相較於前次 Rattle 結果，首段提早，瀏覽器首幀和完整封裝 CPU 沒有同步改善。下節直接交替執行兩版 Rattle，分別觀察索引與記憶體的變化。

## 長片索引與記憶體

用 `tests/hls_bench.py` 比較兩個 Rattle 版本，先逐檔比對 SHA-256，再交替執行。Linux 本機讀取已快取的來源，寫入 tmpfs，沒有 fsync。時間包含 CLI 啟動，首段每 0.2 ms 輪詢。RSS 取自 Linux wait4，短工作可能包含啟動器的記憶體高水位，20 MiB 左右的數字只能當上限參考。

* 索引改為線性合併驗證，免排序與複製。一小時低碼率合成片（灰色畫面加靜音，約 5.5 MiB）用來隔離 sample 數量的影響。e70fb2e 到 d9fb57b，七輪中位數的首段從 15.36 降到 5.81 ms，整支 CPU 從 70.78 降到 61.31 ms。1,802 個檔案全部吻合。
* 改用固定 256 KiB 緩衝區複製媒體。用 300 秒 1080p 測資，d9fb57b 到 dd0744c，四輪中位數，正常兩秒分段 CPU 從 66.40 降到 64.99 ms，152 個檔案吻合。另用 120 秒大分段施壓，峰值 RSS 從 104.31 降到 20.73 MiB，CPU 從 112.91 降到 67.55 ms，五個檔案全部吻合。這個記憶體差幅只適用於大分段。

先保留舊版執行檔為 `build/prior`，再建置新版。用同一台機器重跑兩版，第一輪驗證輸出，不計入統計。

```sh
ffmpeg -v error -f lavfi -i color=c=gray:s=320x180:r=30 -f lavfi -i anullsrc=r=48000:cl=stereo \
  -t 3600 -c:v libx264 -preset ultrafast -g 60 -threads 4 -c:a aac build/hour.mp4
python tests/hls_bench.py build/hour.mp4 --reference build/prior
ffmpeg -v error -f lavfi -i testsrc2=size=1920x1080:rate=30 -f lavfi -i sine=frequency=440:sample_rate=48000 \
  -t 30 -c:v libx264 -preset veryfast -crf 21 -g 60 -sc_threshold 0 -c:a aac -ac 2 -b:a 128k build/clip.mp4
ffmpeg -v error -stream_loop 9 -i build/clip.mp4 -c copy build/long.mp4
python tests/hls_bench.py build/long.mp4 --reference build/prior --rounds 4
python tests/hls_bench.py build/long.mp4 --reference build/prior --rounds 4 --interval 120
```

## 先前基準實驗（a17fa3f）

以 manekineko 5a592a23fbd 的預覽工作為基準，包含批次轉檔和直接播放。這次只測預覽，沒有改線上服務。

中位數。30 秒跑五輪，300 秒跑三輪。後三欄均為 300 秒樣本。CPU 是整個轉換工作的 user + system 秒，包含 Shaka，排除瀏覽器和 HTTP server。額外輸出是落地後的十進位 MB，不含暫存檔。

| 路徑 | 30 秒首幀 | 300 秒首幀 | 300 秒可開始讀取 | CPU 秒 | 額外 MB |
|---|---:|---:|---:|---:|---:|
| batch，720p + AAC → Shaka HLS | 934 ms | 7323 ms | 7195 ms | 90.95 | 136.8 |
| event-720，FFmpeg 邊轉邊播 | 187 ms | 183 ms | 120 ms | 92.45 | 136.8 |
| event-copy，FFmpeg 原碼流 HLS | 100 ms | 105 ms | 40 ms | 0.197 | 268.1 |
| ff-copy，FFmpeg faststart MP4 | 80 ms | 200 ms | 174 ms | 0.210 | 268.2 |
| rattle-copy，Rattle faststart MP4 | 34 ms | 89 ms | 63 ms | 0.062 | 268.2 |
| direct，原始 MP4 + HTTP Range | 19 ms | 24 ms | 0 ms | 0 | 0 |

[30 秒 CSV](preview-30.csv) · [300 秒 CSV](preview-300.csv)

* 300 秒樣本邊轉邊播讓首幀提早約 40 倍，每小時素材仍要約 0.308 CPU 小時。原碼流 HLS 只花約 0.00066 CPU 小時，但每播放一小時約傳 3.22 GB，720p 約 1.64 GB。前者也受原始關鍵幀間隔限制。
* 同樣做 faststart，Rattle 的整檔處理時間約為 FFmpeg 的 36%。兩者都必須讀寫整檔。Rattle a17fa3f 沒有 H.264/AAC 編碼和 HLS 封裝，實驗解碼器也拒絕了本次 High profile 含 B 幀樣本。依 README，現階段只用可信測資。
* 測試採 Ryzen AI MAX+ 395、Linux x86-64、FFmpeg n9.1、Shaka 3.8.0、Chromium 159、hls.js 1.7.4。testsrc2 1080p30 + 合成音訊，H.264/AAC MP4，moov 在尾端，GOP 2 秒。長檔由短檔串接十次。單工、本機快取、loopback HTTP，瀏覽器和腳本已載入。首幀取 requestVideoFrameCallback，position_s 記錄播放位置。EVENT 每約 2 ms 檢查首段與清單，從零開始播。只驗證起播，尚未量完整播放、跳轉、同步或畫質。
* batch 重現 services/encode-server/internal/pipeline/preview.go 的 720p ultrafast 3500k、AAC 128k 分開編碼，以及 packager.go 的 5 秒 segment / 2 秒 fragment。EVENT 用單次 FFmpeg 產生 2 秒 fMP4 HLS，音畫合併。兩者封裝方式不同。測試略過 ffprobe、排隊、下載、發佈與 CDN，不能直接與 Mux 的 ready webhook 或 Graviton4 生產數字比較。

## 試算每月增量成本

manekineko 的 docs/development/self-host-transcoding-design.md 估計停用 Mux 播放可省 US$3,000～4,000/月，容量章節記錄 30 天 2,767 小時素材。兩者僅供設定情境，需用同期間實際可取消帳款和預覽量替換。若目標為原支出的十分之一，每月總增量上限為 US$300～400。

以 2,767 小時全部預覽、觀看含預抓為片長的 10%、留存一天、720p 3.65 Mbps、原檔 7.15 Mbps 試算。假設每千次寫入 $0.005、每 GB 月 $0.025、傳輸每 GB $0.01，均為試算參數。每兩秒寫一段並更新一次清單，略去每支片的固定寫入。

| 情境 | 寫入 | 儲存 | 傳輸 | 小計 | 距 $350 上限 |
|---|---:|---:|---:|---:|---:|
| 全轉 720p | $49.81 | $3.79 | $4.54 | $58.14 | $291.86 |
| 80% 時數直接播，20% 轉 720p | $9.96 | $0.76 | $8.03 | $18.75 | $331.25 |

小計尚未納入額外算力、上傳服務、原檔留存差額、GET、監控、維運、重試及備援。以文件兩台預留主機 $1,400/月均攤，若需增購一台約 $700/月，已超過目標。共用主機也要核算排擠正式轉檔的成本。Terraform production.tfvars 的基準為兩台 c8g.8xlarge，檔案設定三台含暫時擴容，不能假設第三台長期免費。文件記錄三個正式工作並行時 CPU p50 已達 77%。

## 上線前驗證

1. 原檔直接上傳到自有儲存。現有 Mux 路徑等 master 回存，應移出預覽關鍵路徑。僅限有原檔權限的上傳者直接播，使用短效授權、Range 和裝置相容性檢查。上傳原頁也可先用本機 File URL，另測重新整理和跨裝置。
2. runner.go 目前整檔 Download → EncodePreview → PackagePreview → UploadDir。改用可 Range 讀取的來源，先發佈 init 和完整首段，再更新 EVENT 清單並通知前端。清單短快取，片段用版本化網址。正式版完成後切換並清理預覽。尚未產生的片段無法跳轉。
3. 用真實講課、直式手機、HEVC/HDR、無聲、長 GOP 與 4K 做影子測試。相同素材同時量 Mux 和自建從上傳完成到首幀的 p50/p95、卡頓、失敗率、每小時成本，以及正式佇列等待。另測三個正式工作並行時預覽突發負載。按實測相容率與觀看量重算成本。

## 重跑

需要 uv、支援 H.264 的 Chromium、FFmpeg、已編譯的 build/rffmpeg 和 [Shaka Linux x64](https://github.com/shaka-project/shaka-packager/releases/tag/v3.8.0) 放在 build/packager。此次 packager SHA-256 為 225a33d1c3523dc1e80ead90b44266a4f545e8dbdb6ac30e553b8a7e4066096d。

```sh
uv run tests/preview_bench.py /path/to/hls.js/dist/hls.min.js > short.csv
uv run tests/preview_bench.py /path/to/hls.js/dist/hls.min.js --long > long.csv
python tests/preview_cost.py --help
python tests/preview_cost.py --direct 0.8 --mux 3500 --compute 0 --other 0
```

# rattle-ffmpeg

以 Rattle 從零實作影音工具。第一個可執行檔 `rffprobe` 讀取本機 MP4 / M4A 的部分中繼資料，輸出 JSON。執行時不呼叫 FFmpeg，也不解碼影格。

## 建置和執行

使用 Linux x86-64，預設從 `../rattle/rattle` 取得 Rattle 編譯器和標準函式庫。可設定 `RATTLE_ROOT` 指向含有 `library/` 和 `build/rattle` 的目錄，或另用 `RATTLE` 指定編譯器。測試環境使用 RattleNative/rattle 工作樹，HEAD 為 `e63b872a87f055343b360f2e84e20b7d76402f64`。

```sh
./build.sh
./build/rffprobe video.mp4
```

目前使用 `-O3 --unproved`，尚無 AnTT 證明。請先用可信任的本機測試檔。成功回傳 0，開檔或解析失敗回傳 1，參數數量錯誤回傳 2。

## 讀取範圍

- 依 box 大小跳過 mdat，支援 64 位元 extended size 與頂層延伸至檔尾的 box。
- 由 mvhd v0/v1 讀取影片時長，由 hdlr 與 stsd 取得軌道類型、FourCC 和視訊取樣項目的寬高。編輯清單、旋轉或編碼內部裁切可能使播放器或 ffprobe 顯示不同結果。
- 限非分段、已知正片長、最多 256 條音訊或視訊軌，每軌一個 sample description。FourCC 限可列印 ASCII，排除雙引號和反斜線。
- 只檢查讀取所需的結構。成功輸出不保證影音可解碼或檔案完整。尚未支援轉檔、剪輯或通用 ffprobe 參數。

## 重跑測試

需要 Python 3、ffprobe 和支援 libx264、AAC、lavfi 的 ffmpeg。測試會在暫存目錄生成素材，其中一項需要支援稀疏檔案的檔案系統。

```sh
python3 tests/check.py
python3 tests/check.py --bench 50
```

參考指令如下。

```sh
ffprobe -v error -show_entries stream=index,codec_type,codec_tag_string,width,height:format=size,duration -of json video.mp4
```

在 AMD Ryzen AI Max+ 395、Linux x86-64、FFmpeg n9.1 上，使用 3 秒 640×360、30 fps、H.264 + AAC 的合成短片。每項先暖機兩輪，再交錯執行 50 輪，取包含建立程序的耗時中位數，輸出導向 /dev/null。

| 工作 | rffprobe | ffprobe |
| --- | ---: | ---: |
| -version | 0.202 ms | 30.265 ms |
| 讀取指定欄位 | 0.260 ms | 33.791 ms |

單獨列印版本就已經有很大的時間差。ffprobe 會做更廣泛的串流探測，兩者列印的版本資訊量也不同。這只衡量本機啟動 CLI 完成各項工作的延遲，無法據此比較解析演算法、編解碼或轉檔吞吐量。

## 封包索引

```sh
./build/rffprobe -show_packets video.mp4
```

輸出 JSON 的 `packets` 陣列，每筆有 `stream_index`、檔案位移 `pos` 和位元組數 `size`。依檔案位置排序。比對時會將 ffprobe 的相同欄位依 pos 排序。尚未套用 edit list，也沒有 PTS、DTS 或關鍵幀標記。每個 MP4 sample 視為一筆，因此會和合併多個 sample 的解封裝器有差異。

只有指定這個選項才展開 stsz、stsc 和 stco / co64。索引最多容納 200 萬筆非空 sample，並檢查每筆都位於 mdat 內且互不重疊。檔案最多支援 4096 個 mdat。一般資訊查詢不會驗證封包表。

`python3 tests/check.py --bench 30` 也會建立 10 分鐘的 48 kHz 單聲道 AAC 靜音檔並比對所有封包。在上述主機上，28,126 筆封包的 JSON 清單交錯量測 30 輪，中位耗時為 rffprobe 1.131 ms、ffprobe 76.901 ms。包含啟動、索引和 JSON 輸出到 /dev/null。rffprobe 只讀取索引，ffprobe 會讀取封包，因此不能用這組數字估算音訊抽取速度。

# rattle-ffmpeg

以 Rattle 從零實作影音工具。使用 `rffprobe` 讀取本機 MP4 / M4A 的部分中繼資料和封包索引，輸出 JSON。使用 `rffmpeg` 重新封裝 MP4，或抽取 AAC-LC 音軌和 H.264 影像。執行時不呼叫 FFmpeg，也不解碼影格。

## 建置和執行

使用 Linux x86-64，預設從 `../rattle/rattle` 取得 Rattle 編譯器和標準函式庫。可設定 `RATTLE_ROOT` 指向含有 `library/` 和 `build/rattle` 的目錄，或另用 `RATTLE` 指定編譯器。測試環境使用 RattleNative/rattle 工作樹，HEAD 為 `e63b872a87f055343b360f2e84e20b7d76402f64`。

```sh
./build.sh
./build/rffprobe video.mp4
./build/rffmpeg -i video.mp4 -c copy -f mp4 - > faststart.mp4
./build/rffmpeg -i video.mp4 -an -c:v copy -f h264 - > video.h264
./build/rffmpeg -i video.mp4 -vn -c:a copy -f adts - > audio.aac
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
ffprobe -v error -show_entries stream=index,time_base,codec_type,codec_tag_string,width,height:format=size,duration -of json video.mp4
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

輸出 JSON 的 `packets` 陣列。每筆包含 `stream_index`、檔案位移 `pos`、位元組數 `size`、解碼時間 `dts`、播放時間 `pts` 和布林值 `key_frame`。時間戳乘上同一條軌道的 `time_base` 即為秒數。AAC 編碼延遲和 B 幀排序都可能造成負時間戳。

- 依檔案位置排序。測試將 ffprobe 的對應欄位依 pos 排序，並從 flags 取出 K 標記。每個 MP4 sample 視為一筆，因此會和合併多個 sample 的解封裝器有差異。
- 支援 stsz、stsc、stco / co64、stts、ctts v0/v1、stss。沒有 stss 時將所有 sample 標為同步點。沒有 ctts 時 PTS 等於 DTS。
- 支援無編輯清單、單一正常速率媒體段，以及前面加一段空白延遲。只校正時間起點，不依片段長度裁切。format.duration 取自 mvhd，延遲音軌的整片時長可能和 ffprobe 推算值不同。
- 索引最多容納 200 萬筆非空 sample，並檢查每筆都位於 mdat 內且互不重疊。檔案最多支援 4096 個 mdat。一般資訊查詢不展開封包表。

## MP4 重新封裝

```sh
./build/rffmpeg -i video.mp4 -c copy -f mp4 - > faststart.mp4
```

輸出依序是 ftyp、moov、mdat。把索引移到影音資料之前，播放器可先取得軌道資訊。保留原本的軌道、時間表、編輯清單和編碼資料，依檔案位置緊密排列封包並重算 stco 或 co64。略過 free、skip、wide 和未被樣本表引用的影音資料。moov 內的中繼資料仍會保留。

目前只支援已有完整索引、未加密的本機 MP4，沿用輸入檔的 moov 結構。ftyp 內容最多 64 KiB，moov 內容最多 64 MiB。不會自動把超過 32 位元範圍的 stco 升級成 co64。遇到無法處理的頂層 box 或樣本表會停止。請將標準輸出寫入新檔，確認結束碼為 0 後再使用。測試透過 ffprobe 逐包比對 SHA-256、大小、時間戳、長度與旗標。

## 原生 H.264 抽取

```sh
./build/rffmpeg -i video.mp4 -an -c:v copy -f h264 - > video.h264
```

需要一條 avc1 視訊軌。程式從 avcC 讀取 SPS、PPS 和 NAL 長度欄位寬度，將 1、2 或 4 位元組的長度前綴轉成 Annex B 起始碼。每個 IDR 畫面的第一個 IDR slice 前插入一次參數集。輸出不含音訊、MP4 時間戳或編輯清單。暫不支援 avc3、樣本內嵌 SPS / PPS、超過 64 MiB 的單一樣本或超過 1 MiB 的 avcC。遇到後段損壞的樣本時可能留下部分輸出。

測試涵蓋多個 GOP、帶符號的合成時間偏移、faststart 和每幀四個 slice 的影片，逐位元組對照 FFmpeg 的 H.264 輸出。

## 原生 AAC 抽取

```sh
./build/rffmpeg -i video.mp4 -vn -c:a copy -f adts - > audio.aac
```

目前只支援以上參數順序，輸出寫到標準輸出。請選用新的輸出檔名，避免 shell 覆寫既有檔案。需要恰好一條音軌、版本 0 的 mp4a 項目和直接內嵌的 esds，使用 AAC-LC、標準取樣率索引和聲道配置 1 至 7。每個封包最多 8184 位元組，且在檔案中須按解碼順序排列。程式保留原始 AAC 資料並加入 7 位元組 ADTS 標頭，不保留 MP4 的時間戳或編輯清單。遇到讀寫錯誤時可能留下部分輸出。

`python3 tests/check.py --bench 30` 另外產生 10 分鐘、48 kHz 單聲道的 AAC 靜音檔。測試先逐筆比對 28,126 筆封包，再逐位元組比對 311,256 位元組的 ADTS 輸出。單獨交錯測量 30 輪抽取，rffmpeg 中位耗時 1.025 ms、FFmpeg 78.610 ms。另一次交錯比較 Rattle 前後版本，逐包讀取為 4.085 ms，連續緩衝讀取為 0.614 ms。計時包含程序啟動，輸出導向 /dev/null。靜音壓縮後很小，這些結果無法代表一般影音交錯檔的持續吞吐量。

## 授權

本專案採用 [MIT License](LICENSE)。

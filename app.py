import streamlit as st
import sys
import shutil
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

st.set_page_config(
    page_title="野球解説動画 自動編集システム",
    page_icon="⚾",
    layout="wide"
)

TRASH_DIR = Path("assets/trash")
TRASH_DIR.mkdir(exist_ok=True)
players_dir = Path("assets/players")

if "page" not in st.session_state:
    st.session_state.page = "top"
if "save_success" not in st.session_state:
    st.session_state.save_success = None

st.title("⚾ 野球解説動画 自動編集システム")

tab1, tab2, tab3 = st.tabs(["🎬 動画生成", "🖼️ 素材管理", "🗑️ ゴミ箱"])

# ==================
# タブ1: 動画生成
# ==================
with tab1:
    st.markdown("VrewのMP4動画とSRTファイルをアップロードして、画像を自動挿入します。")

    with st.sidebar:
        st.header("⚙️ 設定")

        player_folders = [f.name for f in sorted(players_dir.iterdir()) if f.is_dir()] if players_dir.exists() else []

        if player_folders:
            selected_players = st.multiselect(
                "使用する選手フォルダを選択",
                options=player_folders,
                default=player_folders,
            )
            st.info(f"{len(selected_players)}人の選手素材が選択されています")
        else:
            st.warning("素材がありません")
            selected_players = []

        st.divider()
        use_cache = st.checkbox("ネット検索画像を使用する", value=True)

    st.header("1. ファイルをアップロード")
    col1, col2 = st.columns(2)
    with col1:
        video_file = st.file_uploader("動画ファイル（MP4）", type=["mp4"])
    with col2:
        srt_file = st.file_uploader("字幕ファイル（SRT）", type=["srt"])

    st.header("2. 動画を生成")

    if video_file and srt_file:
        st.success("ファイルが読み込まれました！")

        if st.button("▶ 動画生成を開始", type="primary", use_container_width=True):
            input_dir = Path("input")
            input_dir.mkdir(exist_ok=True)

            video_path = input_dir / "upload.mp4"
            srt_path = input_dir / "upload.srt"

            video_path.write_bytes(video_file.read())
            srt_path.write_bytes(srt_file.read())

            excluded = []
            if selected_players:
                for folder in players_dir.iterdir():
                    if folder.is_dir() and folder.name not in selected_players:
                        excluded.append(folder)
                        folder.rename(folder.parent / f"_{folder.name}")

            try:
                from modules.composer_vrew import build_video_from_vrew

                output_path = "output/final_vrew.mp4"
                log_area = st.empty()
                logs = []

                def progress_callback(msg):
                    logs.append(msg)
                    log_area.text_area("進捗ログ", "\n".join(logs), height=200)

                result = build_video_from_vrew(
                    video_path=str(video_path),
                    srt_path=str(srt_path),
                    output_path=output_path,
                    asset_local_dir="assets/players",
                    asset_cache_dir="assets/cache" if use_cache else "assets/players",
                    progress_callback=progress_callback,
                )

                st.success("✅ 動画生成完了！")

                with open(output_path, "rb") as f:
                    st.download_button(
                        label="⬇ 完成動画をダウンロード",
                        data=f,
                        file_name="完成動画.mp4",
                        mime="video/mp4",
                        use_container_width=True,
                    )

            except Exception as e:
                st.error(f"エラーが発生しました: {e}")

            finally:
                for folder in excluded:
                    renamed = folder.parent / f"_{folder.name}"
                    if renamed.exists():
                        renamed.rename(folder)

    else:
        st.warning("動画ファイルとSRTファイルの両方をアップロードしてください。")

# ==================
# タブ2: 素材管理
# ==================
with tab2:
    st.header("🖼️ 素材管理")

    # 保存完了メッセージ
    if st.session_state.save_success:
        st.success(st.session_state.save_success)
        st.session_state.save_success = None

    if st.session_state.page == "top":
        # =========
        # トップ画面
        # =========
        st.subheader("新しい選手フォルダを追加")
        col1, col2 = st.columns([3, 1])
        with col1:
            new_player_name = st.text_input("選手名を入力", placeholder="例：佐々木朗希")
        with col2:
            st.write("")
            st.write("")
            if st.button("フォルダを作成", use_container_width=True):
                if new_player_name:
                    new_player_dir = players_dir / new_player_name
                    if not new_player_dir.exists():
                        new_player_dir.mkdir(parents=True)
                        st.success(f"✅ 「{new_player_name}」フォルダを作成しました！")
                        st.rerun()
                    else:
                        st.warning(f"「{new_player_name}」フォルダは既に存在します")
                else:
                    st.warning("選手名を入力してください")

        st.divider()

        if st.button("➕ 画像を追加する", type="primary", use_container_width=True):
            st.session_state.page = "upload"
            st.rerun()

        st.divider()

        st.subheader("現在の素材一覧")

        if players_dir.exists():
            for player_dir in sorted(players_dir.iterdir()):
                if not player_dir.is_dir():
                    continue
                images = list(player_dir.rglob("*.jpg")) + list(player_dir.rglob("*.png"))

                with st.expander(f"{player_dir.name}（{len(images)}枚）"):
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        confirm_folder = st.checkbox(
                            f"「{player_dir.name}」フォルダを削除することを確認",
                            key=f"confirm_folder_{player_dir.name}"
                        )
                    with col2:
                        if st.button(
                            "🗑️ フォルダごと削除",
                            key=f"del_folder_{player_dir.name}",
                            disabled=not confirm_folder,
                        ):
                            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                            trash_path = TRASH_DIR / f"{player_dir.name}_{timestamp}"
                            shutil.move(str(player_dir), str(trash_path))
                            st.success(f"「{player_dir.name}」をゴミ箱に移動しました")
                            st.rerun()

                    st.divider()

                    if images:
                        cats = {}
                        for img in images:
                            prefix = img.stem.rsplit("_", 1)[0]
                            cats.setdefault(prefix, []).append(img)

                        for cat, imgs in sorted(cats.items()):
                            st.write(f"**{cat}**（{len(imgs)}枚）")
                            cols = st.columns(5)
                            for j, img in enumerate(imgs):
                                with cols[j % 5]:
                                    st.image(str(img), caption=img.name, use_container_width=True)
                                    del_key = f"confirm_del_{img}"
                                    if st.button("🗑️", key=f"del_btn_{img}", help="削除"):
                                        st.session_state[del_key] = True
                                    if st.session_state.get(del_key):
                                        st.warning(f"「{img.name}」をゴミ箱に移動しますか？")
                                        col_yes, col_no = st.columns(2)
                                        with col_yes:
                                            if st.button("はい", key=f"yes_{img}", type="primary"):
                                                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                                                trash_path = TRASH_DIR / f"{player_dir.name}_{img.name}_{timestamp}"
                                                shutil.move(str(img), str(trash_path))
                                                st.session_state.pop(del_key, None)
                                                st.success(f"{img.name}をゴミ箱に移動しました")
                                                st.rerun()
                                        with col_no:
                                            if st.button("いいえ", key=f"no_{img}"):
                                                st.session_state.pop(del_key, None)
                                                st.rerun()
                    else:
                        st.info("画像がありません")

    elif st.session_state.page == "upload":
        # =========
        # 画像追加画面
        # =========
        if st.button("← 戻る"):
            st.session_state.page = "top"
            st.rerun()

        st.subheader("画像を追加")
        col1, col2 = st.columns(2)
        with col1:
            target_player = st.selectbox(
                "選手を選択",
                options=sorted([f.name for f in players_dir.iterdir() if f.is_dir()]) if players_dir.exists() else [],
            )
        with col2:
            category = st.selectbox(
                "カテゴリを選択",
                options=["打撃", "守備", "笑顔", "インタビュー", "その他"],
            )

        uploaded_images = st.file_uploader(
            "画像をアップロード（複数可）",
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
        )

        if uploaded_images and target_player:
            st.write("**保存するファイル名を設定**")
            target_dir = players_dir / target_player
            existing = list(target_dir.glob(f"{category}_*.jpg")) + list(target_dir.glob(f"{category}_*.png"))
            start_num = len(existing) + 1

            custom_names = []
            for i, img_file in enumerate(uploaded_images):
                original_suffix = Path(img_file.name).suffix.lower()
                default_name = f"{category}_{start_num + i}"
                col1, col2, col3 = st.columns([1, 2, 1])
                with col1:
                    st.image(img_file, width=100)
                with col2:
                    custom_name = st.text_input(
                        "ファイル名（拡張子不要）",
                        value=default_name,
                        key=f"name_{i}_{img_file.name}",
                    )
                with col3:
                    ext_options = [".jpg", ".png", ".jpeg"]
                    default_ext = ext_options.index(original_suffix) if original_suffix in ext_options else 0
                    selected_ext = st.selectbox(
                        "拡張子",
                        options=ext_options,
                        index=default_ext,
                        key=f"ext_{i}_{img_file.name}",
                    )
                    st.caption(f"保存名: {custom_name}{selected_ext}")
                custom_names.append((custom_name, selected_ext, img_file))

            if st.button("📁 画像を保存", type="primary", use_container_width=True):
                target_dir.mkdir(exist_ok=True)
                saved = 0
                errors = []
                for custom_name, suffix, img_file in custom_names:
                    save_path = target_dir / f"{custom_name}{suffix}"
                    if save_path.exists():
                        errors.append(f"「{custom_name}{suffix}」は既に存在します")
                        continue
                    save_path.write_bytes(img_file.read())
                    saved += 1

                for err in errors:
                    st.warning(err)

                if saved > 0:
                    st.session_state.save_success = f"✅ {saved}枚の画像を「{target_player}」に保存しました！"
                    st.session_state.page = "top"
                    st.rerun()

# ==================
# タブ3: ゴミ箱
# ==================
with tab3:
    st.header("🗑️ ゴミ箱")
    st.info("削除したファイルはここから復元できます。")

    trash_items = list(TRASH_DIR.iterdir()) if TRASH_DIR.exists() else []

    if not trash_items:
        st.success("ゴミ箱は空です")
    else:
        st.write(f"**{len(trash_items)}件**のアイテムがあります")

        if st.button("🗑️ ゴミ箱を空にする", type="secondary"):
            shutil.rmtree(TRASH_DIR)
            TRASH_DIR.mkdir()
            st.success("ゴミ箱を空にしました")
            st.rerun()

        st.divider()

        for item in sorted(trash_items, reverse=True):
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                if item.is_dir():
                    img_count = len(list(item.rglob("*.jpg")) + list(item.rglob("*.png")))
                    st.write(f"📁 **{item.name}** （フォルダ・{img_count}枚）")
                else:
                    st.write(f"🖼️ **{item.name}**")
                    if item.suffix in [".jpg", ".jpeg", ".png"]:
                        st.image(str(item), width=100)

            with col2:
                if st.button("↩️ 復元", key=f"restore_{item.name}"):
                    parts = item.name.rsplit("_", 2)
                    if item.is_dir():
                        original_name = "_".join(parts[:-2]) if len(parts) > 2 else item.name
                        restore_path = players_dir / original_name
                    else:
                        original_name = "_".join(parts[:-2]) if len(parts) > 2 else item.name
                        restore_path = players_dir / original_name

                    if restore_path.exists():
                        restore_path = players_dir / f"{original_name}_restored"

                    shutil.move(str(item), str(restore_path))
                    st.success(f"復元しました → {restore_path.name}")
                    st.rerun()

            with col3:
                if st.button("❌ 完全削除", key=f"perm_del_{item.name}"):
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
                    st.success("完全に削除しました")
                    st.rerun()

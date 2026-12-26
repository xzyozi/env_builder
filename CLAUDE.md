# Claude Code 用エントリポイント

このリポジトリの開発規約・運用鉄則・ワークフローは、ツール非依存の知識ベースとして
**`.agent/` 配下に集約**している。ルート `AGENTS.md` と同じ内容を指すポインタである。

## 絶対に守ること（最初に確認）

ポインタ先を読む前でも、次は常に守る。詳細・根拠は `.agent/rules/operation-safety.md`。

- sudo / su は使わない。root が要る操作は root ログイン定義（例: `dst_root`）を使う。
- 参照元（`src` / `src2` 等、Read-Only 分類ターゲット）は書き込み禁止。許可するのは、読み取りと、
  コピーによる取得だけ。root 定義での読み取りは確認なしで可（使う定義は引数で明示する）。
- `remote_exec` は原則として調査・検証のみに限定し、`dst` への変更は必ず `desired_state/` 経由で行う
  （事前退避・ロールバックのファイル操作、または明示合意済み操作を除く）。
- 初回構成・競合・道筋変更時は壁打ちで合意を取り、合意済み範囲の構築は確認待ちで止まらずに進める。
  上書き・設定変更の前には必ず事前退避（`cp -a` 等）を取り、既存の環境を壊したらまず元に戻し、
  調査結果を添えて引き継ぐ（詳細は `operation-safety.md`）。
- OSS・認証情報・作業成果物はコミットしない（`.gitignore` 準拠）。パスワードは環境変数で渡し、コマンドラインに直書きしない。
- 破壊的・不可逆な操作と、承認が必要な操作は、実行前にユーザーへ内容と影響を提示して**応答を待つ**。承認を自動で通す設定でも、確認なしに進めない。

## 読み込むもの

作業を始める前に、以下を読み込んで準拠すること。

- 基本指示: `.agent/instructions.md`
- 運用の鉄則（最重要 / sudo・su 禁止、参照元書込禁止、探索と適用の分離、事前退避）: `.agent/rules/operation-safety.md`
- Git 運用: `.agent/rules/git-workflow.md`
- コーディング規約: `.agent/rules/coding-style.md`
- 課題管理: `.agent/rules/issue-tracking.md`（手順は `.agent/skills/issue-tracking/SKILL.md`）。project の作業を始めるとき `docs/issues/INDEX.md` を読み、終えるとき状態と未決事項を更新する
- 転送前の事前チェック（容量の基準と、自動実行の範囲）: `.agent/references/preflight.md`
- スクリプト仕様と境界: `.agent/references/scripts.md`
- 各種ワークフロー: `.agent/skills/<name>/SKILL.md`

`.agent/skills/` の各 SKILL.md は、frontmatter（`name` / `description` /
`allowed-tools`）付きの手順書。ただし配置が `.agent/skills/` のため、Claude Code の
スキルとしては**自動検出されない**。必要な手順は、対応する `SKILL.md` を自分で開いて
読むこと（`context` スキルで一括読込もできる）。`allowed-tools` は Claude Code 形式の
ツール名で、他のツールでは無視される。

Claude Code のスキルとして使いたい場合は、`.claude/skills/<name>/` へ `SKILL.md` を
リンクまたはコピーする（ローカルでの任意の対応。リポジトリには含めない）。

詳細は `AGENTS.md` を参照。

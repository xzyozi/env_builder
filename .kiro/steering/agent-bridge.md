---
inclusion: always
---

# Project Agent Steering（.agent/ へのブリッジ）

このプロジェクト（env_builder）の開発ルール・運用鉄則・スクリプト仕様・ワークフローは、
ツール非依存の知識ベースとして **`.agent/` 配下に集約**している。二重管理を避けるため、
Kiro 固有の場所には規約本体を置かず、このブリッジから `.agent/` を参照する。

作業を行う際は、状況に応じて以下を読み込んで準拠すること。

- 基本指示・役割: `.agent/instructions.md`
- 運用の鉄則（最重要）: `.agent/rules/operation-safety.md`
  - sudo / su は使わない。root が要る操作は root ログイン定義を使う。
  - 参照元（Read-Only 分類ターゲット）は書き込み禁止。読み取り・コピー取得に限っては root 定義も確認なしで使用可。
  - 探索と適用の分離: `remote_exec` は調査・検証のみに限定し（事前退避・ロールバック等の例外を除く）、`dst` の変更は必ず `desired_state/` 経由で行う。
  - 事前退避の義務化: `dst` の上書き・変更前には必ず権限ごと事前退避（`cp -a` 等）を取る。
  - 承認が必要な操作は、内容と影響を提示して応答を待つ。
  - OSS・認証情報・作業成果物はコミットしない。
- Git 運用: `.agent/rules/git-workflow.md`
- 配下プロジェクト管理: `.agent/rules/project-management.md`
- 課題管理: `.agent/rules/issue-tracking.md`（手順は `.agent/skills/issue-tracking/SKILL.md`）
  - project の作業を始めるとき `docs/issues/INDEX.md` を読み、終えるとき状態と未決事項を更新する。
- コーディング規約: `.agent/rules/coding-style.md`
- 転送前の事前チェック（容量の基準と、自動実行の範囲）: `.agent/references/preflight.md`
- スクリプト仕様と境界: `.agent/references/scripts.md`
- 各種ワークフロー: `.agent/skills/` 配下の各 `SKILL.md`
  （context / project-initialization / issue-tracking / connectivity-check / probe-src /
  remote-investigation / sync-artifacts / container / env-provisioning）
- 初期設定用サブエージェント/対話定義: `.kiro/agents/project-initializer.md`
- 初期設定手順: `.agent/skills/project-initialization/SKILL.md`

基本は親エージェントが初期化から環境整備（5フェーズ制御サイクル）までを一気通貫で主導する。
初期壁打ちだけを独立して行いたい場合やサブエージェントとして切り出す場合は `project-initializer` を利用でき、
初期化後に疎通確認や環境整備（`env-provisioning`）へ繋ぐ。

以下の3ファイルは作業の前提となるため、このsteeringに本文を取り込む。

#[[file:.agent/instructions.md]]

#[[file:.agent/rules/operation-safety.md]]

#[[file:.agent/rules/project-management.md]]

ルートの `AGENTS.md` も同じ `.agent/` を指すエントリポイントである。

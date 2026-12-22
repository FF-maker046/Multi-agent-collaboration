import {
  Kanban,
  MessageSquare,
  Moon,
  Plus,
  Search,
  Settings,
  Sun,
  Terminal,
  Trash2,
  User,
  UserPlus,
  Users,
} from "lucide-react";
import { useMemo, useState } from "react";
import type {
  AgentCatalogItem,
  ConversationMemberCreate,
  ConversationSummary,
} from "../types";
import { AgentIcon } from "./AgentIcon";
import { BrandMark } from "./BrandMark";

export type SidebarNavTab = "chat" | "contacts" | "kanban" | "memory" | "tasks" | "settings";

interface Props {
  tab: SidebarNavTab;
  theme: "dark" | "light";
  onTabChange: (tab: SidebarNavTab) => void;
  onToggleTheme: () => void;
  agents: AgentCatalogItem[];
  selectedAgentId: string | null;
  onSelectAgent: (agentId: string) => void;
  conversations: ConversationSummary[];
  activeConvId: string | null;
  activeCollabCount: number;
  pendingTaskCount: number;
  onSelectConversation: (convId: string) => void;
  onDeleteConversation: (convId: string) => Promise<void>;
  onOpenAdvancedModal: (presetMembers?: ConversationMemberCreate[]) => void;
  onOpenAddAgent: () => void;
  userAvatar?: string;
  onEditUserAvatar?: () => void;
}

function getAgentIconKey(agent: AgentCatalogItem) {
  return agent.is_custom ? agent.icon || "bot" : agent.engine;
}

/**
 * 简洁双列导航侧栏：
 * - 左侧 52px 主导航轨：会话 / 通讯录 / 协作看板 / 终端总控台 + 底部主题与设置
 * - 第二栏按职责严格单一：聊天态只看消息列表，通讯录态纯净展示 Agent 好友列表
 */
export function WeChatSidebar({
  tab,
  theme,
  onTabChange,
  onToggleTheme,
  agents,
  selectedAgentId,
  onSelectAgent,
  conversations,
  activeConvId,
  activeCollabCount,
  pendingTaskCount,
  onSelectConversation,
  onDeleteConversation,
  onOpenAdvancedModal,
  onOpenAddAgent,
  userAvatar,
  onEditUserAvatar,
}: Props) {
  const [keyword, setKeyword] = useState("");

  const isContactsPane = tab === "contacts";
  // 通讯录仅展示真实 Agent 与用户自定义 Agent，隐藏测试用 mock 模拟器
  const realAgents = useMemo(() => agents.filter((a) => a.id !== "mock"), [agents]);

  const filteredAgents = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    if (!q) return realAgents;
    return realAgents.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        a.engine.toLowerCase().includes(q) ||
        a.description.toLowerCase().includes(q)
    );
  }, [realAgents, keyword]);

  const builtinAgents = filteredAgents.filter((a) => !a.is_custom);
  const customAgents = filteredAgents.filter((a) => a.is_custom);

  const filteredConvs = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((c) => c.title.toLowerCase().includes(q));
  }, [conversations, keyword]);

  const resolveMemberIcon = (member: { agent_key: string; engine: string; role: string }) => {
    const found = agents.find(
      (a) =>
        (a.is_custom && (member.role === a.id || member.agent_key.startsWith(`${a.id}_`))) ||
        (!a.is_custom && a.engine === member.engine)
    );
    if (found) return getAgentIconKey(found);
    return member.engine !== "default" ? member.engine : member.role;
  };

  const renderAgentRow = (agent: AgentCatalogItem) => {
    const isSelected = selectedAgentId === agent.id && tab === "contacts";
    return (
      <button
        key={agent.id}
        type="button"
        className={`wx-agent-row ${isSelected ? "selected-profile" : ""}`}
        style={{ width: "100%", textAlign: "left" }}
        onClick={() => onSelectAgent(agent.id)}
        title={`查看「${agent.name}」名片`}
      >
        <span className="wx-agent-avatar icon-avatar">
          <AgentIcon agent={getAgentIconKey(agent)} size={15} />
          <span className={`wx-online-dot ${agent.available ? "on" : ""}`} />
        </span>
        <span className="wx-agent-text-col">
          <span className="wx-agent-name">{agent.name}</span>
          <span className="wx-agent-status">{agent.status_label}</span>
        </span>
      </button>
    );
  };

  return (
    <aside className="wx-sidebar">
      <nav className="wx-rail" aria-label="主导航">
        <button
          type="button"
          className="wx-rail-brand"
          title="多智能体自主协作开发平台 V1.0"
          onClick={() => onTabChange("chat")}
        >
          <BrandMark size={19} />
        </button>

        <div className="wx-rail-group">
          <button
            type="button"
            className={`wx-rail-btn ${tab === "chat" ? "active" : ""}`}
            title="会话与群聊"
            onClick={() => onTabChange("chat")}
          >
            <MessageSquare size={18} strokeWidth={1.85} />
            {conversations.length > 0 && tab !== "chat" && <span className="wx-rail-dot" />}
          </button>
          <button
            type="button"
            className={`wx-rail-btn ${tab === "contacts" ? "active" : ""}`}
            title="Agent 通讯录"
            onClick={() => onTabChange("contacts")}
          >
            <Users size={18} strokeWidth={1.85} />
          </button>
          <button
            type="button"
            className={`wx-rail-btn ${tab === "kanban" ? "active" : ""}`}
            title="协作看板（Worktrees）"
            onClick={() => onTabChange("kanban")}
          >
            <Kanban size={18} strokeWidth={1.85} />
            {activeCollabCount > 0 && <span className="wx-rail-badge">{activeCollabCount}</span>}
          </button>
          <button
            type="button"
            className={`wx-rail-btn ${tab === "tasks" ? "active" : ""}`}
            title="编程终端总控台"
            onClick={() => onTabChange("tasks")}
          >
            <Terminal size={18} strokeWidth={1.85} />
            {pendingTaskCount > 0 && <span className="wx-rail-dot red" />}
          </button>
        </div>

        <div className="wx-rail-group wx-rail-bottom">
          {onEditUserAvatar && (
            <button
              type="button"
              className="rail-user-avatar"
              title="点击更换我的头像"
              onClick={onEditUserAvatar}
              aria-label="更换我的头像"
            >
              {userAvatar ? (
                <img src={userAvatar} alt="我" />
              ) : (
                <User size={15} strokeWidth={1.8} />
              )}
            </button>
          )}
          <button
            type="button"
            className="wx-rail-btn"
            title={theme === "dark" ? "切换到浅色模式" : "切换到暗色模式"}
            onClick={onToggleTheme}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button
            type="button"
            className={`wx-rail-btn ${tab === "settings" ? "active" : ""}`}
            title="设置"
            onClick={() => onTabChange("settings")}
          >
            <Settings size={18} />
          </button>
        </div>
      </nav>

      <div className="wx-pane">
        <div className="wx-search-bar">
          <div className="wx-search-input-wrap">
            <Search size={13} className="wx-search-icon" />
            <input
              className="wx-search-input"
              placeholder={isContactsPane ? "搜索 Agent" : "搜索会话"}
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="wx-add-btn"
            title={isContactsPane ? "添加自定义 Agent" : "发起群聊"}
            onClick={() => (isContactsPane ? onOpenAddAgent() : onOpenAdvancedModal())}
          >
            {isContactsPane ? <UserPlus size={14} /> : <Plus size={14} />}
          </button>
        </div>

        {isContactsPane ? (
          <div className="wx-pane-scroll">
            <div className="wx-section">
              <div className="wx-section-head">
                <span>内置 Agent</span>
                <span className="wx-section-meta">{builtinAgents.length}</span>
              </div>
              <div className="wx-agent-list">{builtinAgents.map(renderAgentRow)}</div>
            </div>

            <div className="wx-section">
              <div className="wx-section-head">
                <span>自定义 Agent</span>
                <span className="wx-section-meta">{customAgents.length}</span>
              </div>
              {customAgents.length === 0 ? (
                <div className="wx-empty-line">点右上角图标添加更多 API 或 CLI Agent。</div>
              ) : (
                <div className="wx-agent-list">{customAgents.map(renderAgentRow)}</div>
              )}
            </div>
          </div>
        ) : (
          <div className="wx-pane-scroll">
            <div className="wx-section">
              <div className="wx-section-head">
                <span>消息列表</span>
                <span className="wx-section-meta">{filteredConvs.length}</span>
              </div>

              {filteredConvs.length === 0 ? (
                <div className="wx-empty-line">
                  暂无会话。点左侧通讯录选人，或点右上角 + 发起群聊。
                </div>
              ) : (
                <div className="wx-conv-list">
                  {filteredConvs.map((c) => {
                    const members = c.members ?? [];
                    const isActive = activeConvId === c.id && tab === "chat";
                    const memberCount = c.member_count || members.length || 1;
                    return (
                      <div key={c.id} className={`wx-conv-row ${isActive ? "active" : ""}`}>
                        <button
                          type="button"
                          className="wx-conv-main"
                          onClick={() => onSelectConversation(c.id)}
                        >
                          {members.length <= 1 ? (
                            <span className="wx-group-avatar single">
                              <AgentIcon
                                agent={members[0] ? resolveMemberIcon(members[0]) : "codex"}
                                size={16}
                              />
                            </span>
                          ) : (
                            <span className="wx-group-avatar grid">
                              {members.slice(0, 4).map((m, i) => (
                                <span key={`${m.id}_${i}`} className="wx-grid-cell">
                                  <AgentIcon agent={resolveMemberIcon(m)} size={10} />
                                </span>
                              ))}
                            </span>
                          )}
                          <span className="wx-conv-info">
                            <span className="wx-conv-top">
                              <span className="wx-conv-title">{c.title}</span>
                              {memberCount > 1 && (
                                <span className="conv-count-badge">{memberCount}人</span>
                              )}
                            </span>
                            <span className="wx-conv-sub">
                              {memberCount === 1
                                ? `1v1 · ${members[0]?.display_name ?? "Agent"}`
                                : members.map((m) => m.display_name).slice(0, 3).join("、")}
                            </span>
                          </span>
                        </button>
                        <button
                          type="button"
                          className="icon-btn-ghost wx-conv-del"
                          title="删除会话"
                          onClick={() => void onDeleteConversation(c.id)}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

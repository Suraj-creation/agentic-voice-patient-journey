import { AppShell } from "@astryxdesign/core/AppShell";
import { DropdownMenu } from "@astryxdesign/core/DropdownMenu";
import { LinkProvider } from "@astryxdesign/core/Link";
import { SideNav, SideNavItem } from "@astryxdesign/core/SideNav";
import { ChevronDown, LogOut, UserCog } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { BrandMark } from "@/components/common/BrandMark";
import { NotificationBell } from "@/components/common/NotificationBell";
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { filterNav, findActive, isItemActive, type NavGroup } from "@/components/common/nav";
import { useAuth } from "@/context/AuthContext";
import { humanize } from "@/lib/format";

export type { NavGroup, NavItem } from "@/components/common/nav";

function Breadcrumbs({ groups, pathname }: { groups: NavGroup[]; pathname: string }) {
  const active = findActive(groups, pathname);
  if (!active) return null;
  const { group, item } = active;
  const nested = pathname.replace(/\/$/, "") !== item.to && !item.end;
  const crumbs: Array<{ label: string; to?: string }> = [];
  if (groups.length > 1) crumbs.push({ label: group.label });
  crumbs.push({ label: item.label, to: nested ? item.to : undefined });
  if (nested) crumbs.push({ label: item.subpage ?? "Details" });
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1.5 text-[13px] text-ink-3">
        {crumbs.map((c, i) => (
          <li key={`${c.label}-${i}`} className="flex min-w-0 items-center gap-1.5">
            {i > 0 && <span aria-hidden="true">/</span>}
            {c.to ? (
              <Link to={c.to} className="truncate hover:text-brand-800 hover:underline">
                {c.label}
              </Link>
            ) : (
              <span
                className={i === crumbs.length - 1 ? "truncate font-semibold text-ink" : "truncate"}
                aria-current={i === crumbs.length - 1 ? "page" : undefined}
              >
                {c.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

export function PortalLayout({
  portalTitle,
  portalSubtitle,
  groups,
  navId,
  showNotifications = false,
  profilePath,
  children,
}: {
  portalTitle: string;
  portalSubtitle?: string;
  groups: NavGroup[];
  /** Storage key suffix for remembering collapsed groups. */
  navId: string;
  showNotifications?: boolean;
  profilePath?: string;
  children: React.ReactNode;
}) {
  const { user, logout, loading } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();

  const scrollRef = useRef<HTMLDivElement>(null);
  // Each page starts at the top; the scroll container is the shell, not the window.
  useEffect(() => {
    scrollRef.current?.scrollTo?.(0, 0);
  }, [pathname]);

  const visibleGroups = filterNav(groups, user?.role);
  const active = findActive(visibleGroups, pathname);
  // A page the role may not use (typed URL or old bookmark) goes to the portal home.
  const requested = findActive(groups, pathname);
  // Wait for the session to resolve: with no role yet, every restricted page would look blocked.
  const blocked = !loading && requested && !active && visibleGroups[0]?.items[0];
  const fullBleed = Boolean(active?.item.fullBleed);

  const storageKey = `pja_nav_${navId}`;
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() => {
    try {
      return JSON.parse(localStorage.getItem(storageKey) || "{}") as Record<string, boolean>;
    } catch {
      return {};
    }
  });
  const setGroupCollapsed = (id: string, value: boolean) =>
    setCollapsed((prev) => {
      const next = { ...prev, [id]: value };
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        // Storage may be unavailable (private mode); the preference just is not remembered.
      }
      return next;
    });

  const handleLogout = () => {
    logout();
    navigate(user?.role === "patient" ? "/login" : "/staff/login");
  };

  const grouped = visibleGroups.length > 1;
  const renderItem = (item: NavGroup["items"][number]) => (
    <SideNavItem
      key={item.to}
      label={item.label}
      href={item.to}
      icon={<item.icon className="h-4 w-4" />}
      isSelected={isItemActive(item, pathname) && active?.item.to === item.to}
    />
  );

  if (blocked) return <Navigate to={visibleGroups[0].items[0].to} replace />;

  return (
    <LinkProvider component={Link}>
      <AppShell
        height="fill"
        contentPadding={0}
        sideNav={
          <SideNav
            aria-label={portalTitle}
            header={
              <Link to="/" className="flex items-center gap-2.5 px-2 py-1.5" aria-label="Purposive Multispeciality Hospital home">
                <BrandMark />
                <span className="min-w-0 leading-tight">
                  <span className="block truncate text-sm font-semibold text-ink">Purposive</span>
                  <span className="block truncate text-xs text-ink-3">{portalSubtitle ?? portalTitle}</span>
                </span>
              </Link>
            }
            footer={
              <div className="flex items-center gap-2.5 p-2">
                <PersonAvatar name={user?.full_name ?? "?"} size="sm" />
                <div className="min-w-0 text-sm leading-tight">
                  <div className="truncate font-medium text-ink">{user?.full_name}</div>
                  <div className="truncate text-xs text-ink-3">{humanize(user?.role)}</div>
                </div>
              </div>
            }
          >
            {grouped
              ? visibleGroups.map((group) => {
                  const hasActive = active?.group.id === group.id;
                  const isCollapsed = hasActive ? false : Boolean(collapsed[group.id]);
                  return group.items.length === 1 ? (
                    renderItem(group.items[0])
                  ) : (
                    <SideNavItem
                      key={group.id}
                      label={group.label}
                      icon={<group.icon className="h-4 w-4" />}
                      collapsible={{
                        isCollapsed,
                        onCollapsedChange: (value: boolean) => setGroupCollapsed(group.id, value),
                      }}
                    >
                      {group.items.map(renderItem)}
                    </SideNavItem>
                  );
                })
              : visibleGroups.flatMap((g) => g.items.map(renderItem))}
          </SideNav>
        }
      >
        <div className="flex h-full min-h-0 flex-col">
          <div className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-line bg-surface px-4 sm:px-6">
            <Breadcrumbs groups={visibleGroups} pathname={pathname} />
            <div className="flex shrink-0 items-center gap-1">
              {showNotifications && <NotificationBell />}
              <DropdownMenu
                placement="below"
                alignment="end"
                menuWidth={240}
                header={
                  <div className="px-3 py-2">
                    <div className="truncate text-sm font-semibold text-ink">{user?.full_name}</div>
                    <div className="truncate text-xs text-ink-3">{user?.email}</div>
                  </div>
                }
                items={[
                  ...(profilePath
                    ? [
                        {
                          id: "profile",
                          label: "Profile & settings",
                          icon: <UserCog className="h-4 w-4" />,
                          onClick: () => navigate(profilePath),
                        },
                      ]
                    : []),
                  {
                    id: "signout",
                    label: "Sign out",
                    icon: <LogOut className="h-4 w-4" />,
                    onClick: handleLogout,
                  },
                ]}
                renderTrigger={(triggerProps) => (
                  <button
                    {...triggerProps}
                    type="button"
                    aria-label="Account menu"
                    className="flex cursor-pointer items-center gap-2 rounded-full py-1 pl-1 pr-2 transition-colors hover:bg-brand-50"
                  >
                    <PersonAvatar name={user?.full_name ?? "?"} size="sm" />
                    <ChevronDown className="h-4 w-4 text-ink-3" aria-hidden="true" />
                  </button>
                )}
              />
            </div>
          </div>
          {fullBleed ? (
            <div className="min-h-0 flex-1">{children}</div>
          ) : (
            <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
              <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">{children}</div>
            </div>
          )}
        </div>
      </AppShell>
    </LinkProvider>
  );
}

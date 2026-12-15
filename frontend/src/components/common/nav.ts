import type React from "react";

import type { UserRole } from "@/types/api";

export interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  /** Match the exact path only (for index routes such as the overview). */
  end?: boolean;
  /** Page manages its own padding and height (for example the chat). */
  fullBleed?: boolean;
  /** Roles that see this entry. Omitted means every role of the portal. */
  roles?: UserRole[];
  /** Breadcrumb label for pages nested below `to` (for example a detail page). */
  subpage?: string;
}

export interface NavGroup {
  id: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  items: NavItem[];
}

/** Keep only entries the role may see; groups left empty disappear. */
export function filterNav(groups: NavGroup[], role: UserRole | undefined): NavGroup[] {
  return groups
    .map((g) => ({
      ...g,
      items: g.items.filter((item) => !item.roles || (role !== undefined && item.roles.includes(role))),
    }))
    .filter((g) => g.items.length > 0);
}

export function isItemActive(item: NavItem, pathname: string): boolean {
  return item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`);
}

/** The most specific matching entry (longest `to`) and its group. */
export function findActive(
  groups: NavGroup[],
  pathname: string
): { group: NavGroup; item: NavItem } | null {
  let best: { group: NavGroup; item: NavItem } | null = null;
  for (const group of groups) {
    for (const item of group.items) {
      if (isItemActive(item, pathname) && (!best || item.to.length > best.item.to.length)) {
        best = { group, item };
      }
    }
  }
  return best;
}

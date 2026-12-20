export interface MapDoctor {
  id: string;
  full_name: string;
  specialisation: string;
}

export interface MapRoom {
  code: string;
  block: string;
  name: string;
  purpose: string;
  category: "arrival" | "consultation" | "diagnostics" | "services" | "care";
  department: string | null;
  aliases: string[];
  directions: string[];
  doctors: MapDoctor[];
}

export interface MapFloor {
  level: number;
  label: string;
  rooms: MapRoom[];
}

export interface HospitalMap {
  timezone: string;
  blocks: Record<string, string>;
  floors: MapFloor[];
}

export interface MapSlot {
  scheduled_at: string;
  duration_minutes: number;
}

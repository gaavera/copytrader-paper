/** Tipos del API. Reflejan los esquemas de `backend/biosphere/backend/app.py`. */

export type Role = "viewer" | "operator" | "admin";
export type ControlMode = "manual" | "assisted" | "automatic";
export type CommandStatus = "pending" | "proposed" | "applied" | "rejected" | "expired";
export type Severity = "info" | "warning" | "critical";
export type Priority = "high" | "medium" | "low";

export interface Identity {
  username: string;
  role: Role;
}

export interface GreenhouseOut {
  id: number;
  name: string;
  floor_area_m2: number;
  timezone: string;
  crop: string;
  control_mode: ControlMode;
  device_mode: string;
}

export interface SensorOut {
  id: string;
  variable: string;
  label: string;
  unit: string;
  location: string;
  sampling_seconds: number;
  operating_min: number;
  operating_max: number;
  enabled: boolean;
  status: "ok" | "suspect" | "fault" | "stale" | "offline" | "disabled";
  value: number | null;
  value_ts: string | null;
  last_ts: string | null;
  source: string | null;
  target: [number, number] | null;
  in_target: boolean | null;
  change_1h: number | null;
}

export interface ActuatorOut {
  id: string;
  type: string;
  label: string;
  location: string;
  modulating: boolean;
  enabled: boolean;
  level: number;
  power_w: number;
  rated_power_w: number;
  notes: string[];
  hours_today: number;
}

export interface AlertOut {
  id: number;
  key: string;
  severity: Severity;
  message: string;
  opened_at: string;
  closed_at: string | null;
  acknowledged_by: string | null;
}

export interface CycleOut {
  id: number;
  crop: string;
  slug: string;
  planted_on: string;
  ended_on: string | null;
  day: number;
  expected_days: [number, number];
  plants_per_m2: number;
  measured_yield_kg_m2: number | null;
}

export interface WeatherOut {
  ts: string;
  provider: string;
  source: string;
  temperature_c: number;
  relative_humidity_pct: number;
  solar_radiation_w_m2: number;
  wind_speed_m_s: number;
}

export interface Snapshot {
  greenhouse: GreenhouseOut;
  server_time: string;
  engine_ts: string;
  online: boolean;
  is_day: boolean;
  cycle: CycleOut;
  sensors: SensorOut[];
  actuators: ActuatorOut[];
  alerts: AlertOut[];
  pending_approvals: number;
  weather: WeatherOut | null;
  vpd_kpa: number | null;
  estimates: Record<string, number>;
  model_version: string;
}

export interface SeriesPoint {
  ts: string;
  avg: number | null;
  min: number | null;
  max: number | null;
}

export interface Series {
  variable: string;
  unit: string;
  source: string;
  bucket_seconds: number;
  points: SeriesPoint[];
}

export interface CommandOut {
  id: number;
  actuator_id: string;
  label: string;
  origin: string;
  status: CommandStatus;
  requested_level: number;
  applied_level: number | null;
  reason: string;
  notes: string[];
  username: string | null;
  issued_at: string;
  expires_at: string;
  resolved_at: string | null;
}

export interface ControlSettings {
  heating_enabled: boolean;
  ventilation_enabled: boolean;
  cooling_enabled: boolean;
  irrigation_enabled: boolean;
  dosing_enabled: boolean;
  lighting_enabled: boolean;
  heating_offset: number;
  ventilation_offset: number;
  irrigation_depletion: number;
}

export interface Setpoints {
  heating_day: number;
  heating_night: number;
  ventilation_day: number;
  ventilation_night: number;
  humidity_max: number;
  moisture_start: number;
  moisture_stop: number;
  ec: [number, number];
  ph: [number, number];
  dli: number;
}

export interface ControlOut {
  mode: ControlMode;
  settings: ControlSettings;
  setpoints: Setpoints;
}

export interface Activity {
  ts: string;
  kind: string;
  title: string;
  detail: string;
  severity: string;
}

export interface Recommendation {
  key: string;
  problem: string;
  variable: string | null;
  evidence: string;
  action: string;
  priority: Priority;
  impact: string;
  confidence: Priority;
  confidence_reason: string;
  saving: string | null;
  actuator: string | null;
  level: number | null;
}

export interface Band {
  ts: string;
  low: number;
  median: number;
  high: number;
}

export interface Projection {
  model_version: string;
  source: "predicted";
  issued_at: string;
  members: number;
  method: string;
  biomass: Band[];
  water_stress_risk: number;
  fungal_risk: number;
  daily_growth: Band;
  harvest_on: string;
  fresh_yield: Band | null;
  fresh_yield_note: string;
  limitations: string[];
}

export interface ModelCard {
  name: string;
  kind: string;
  status: "active" | "pending";
  version: string | null;
  inputs: string;
  target: string;
  validation: string;
  limitations: string;
}

export interface UsageDay {
  day: string;
  irrigation_l: number;
  cooling_l: number;
  drainage_l: number;
  heat_kwh: number;
  fertiliser_g: number;
  electricity_kwh: Record<string, number>;
  cost: number;
}

export interface Statistic {
  variable: string;
  label: string;
  unit: string;
  mean: number | null;
  minimum: number | null;
  maximum: number | null;
  deviation: number | null;
  in_target: number | null;
  availability: number;
  count: number;
}

export interface Totals {
  water_l: number;
  drainage_l: number;
  transpiration_l: number;
  electricity_kwh: number;
  heat_kwh: number;
  fertiliser_g: number;
  co2_kg: number;
  growth_g: number;
  water_stress_h: number;
  heat_stress_h: number;
  wet_h: number;
}

export interface TwinPoint {
  hour: number;
  temperature: number;
  outdoor_temperature: number;
  humidity: number;
  moisture: number;
  ec: number;
  growth: number;
  water: number;
  energy: number;
  fungal_risk: number;
}

export interface TwinResult {
  totals: Totals;
  cost: number;
  final_ec: number;
  max_fungal_risk: number;
  min_temperature: number;
  max_temperature: number;
  points: TwinPoint[];
}

export interface Scenario {
  strategy: "conventional" | "automatic";
  outdoor_temperature: number;
  outdoor_humidity: number;
  solar_peak: number;
  wind: number;
  co2: number;
  initial_moisture: number;
  irrigations_per_day: number;
  ventilation: number;
  lighting_hours: number;
  nutrient_ec: number;
  initial_biomass: number;
}

export interface Strategy {
  name: string;
  settings: ControlSettings;
  cost: number;
  stress_penalty: number;
  growth_penalty: number;
  objective: number;
  totals: Totals;
  explanation: string;
}

export interface VariableOut {
  id: string;
  label: string;
  unit: string;
  minimum: number;
  maximum: number;
  sampling_seconds: number;
}

export interface CropSummary {
  slug: string;
  name: string;
  version: number;
}

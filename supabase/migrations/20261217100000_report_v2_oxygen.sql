-- Dhruva Setu: report contract version 2 (oxygen on the air).
--
-- What this changes
--   private.contract   adds version 2: the same 50 bytes and the same tag as version 1, but the backlog takes
--                      one byte (byte 40, 255 = 255 or more) and byte 41 carries the dissolved oxygen of the
--                      buoy's last winch cycle, 0.1 mg/L (255 = none). Decoded as "o2_mg_l".
--   nothing else       private.unpack() already reads every version listed in private.contract, and
--                      public.ingest() checks 50 bytes and the tag over the first 42, as before. Version-1 frames
--                      are read exactly as before. The made-up buoy (private.pack) stays on version 1.
--
-- When: install this BEFORE any buoy or shore receiver is built with DS_REPORT_V2 1. Until then the buoys
-- keep sending version 1 and this changes nothing that is shown.
--
-- How to install: paste the whole file into the SQL editor of the project and run it. It checks itself at
-- the end and undoes everything if a check fails. Running it again is harmless.

begin;

insert into private.contract (version, definition)
values (2, $contract${
  "name": "dhruvasetu.report",
  "version": 2,
  "byte_order": "little",
  "payload_bytes": 42,
  "tag_bytes": 8,
  "tag": "First 8 bytes of AES-128-CMAC (RFC 4493) over the 42 payload bytes. One key per buoy.",
  "size_rule": "42 + 8 = 50 bytes: one Iridium SBD credit (charged per 50 bytes) and within the 51-byte limit of the slowest LoRaWAN data rates.",
  "changes": "Version 2 is version 1 with the backlog in one byte (byte 40) and the dissolved oxygen of the last winch cycle in byte 41, 0.1 mg/L. Same 50 bytes, same tag.",
  "fields": [
    { "name": "header", "type": "u8", "title": "Format version and message type", "note": "High nibble: version. Low nibble: type, 0 = report." },
    { "name": "buoy", "type": "u8", "title": "Buoy number" },
    { "name": "seq", "type": "u16", "title": "Report counter" },
    { "name": "time", "type": "u32", "unit": "s", "title": "Time of measurement, seconds since 1970-01-01 UTC", "invalid": 0 },
    { "name": "lat", "type": "i32", "scale": 1e-7, "unit": "°", "title": "Latitude, north positive", "invalid": 2147483647 },
    { "name": "lon", "type": "i32", "scale": 1e-7, "unit": "°", "title": "Longitude, east positive", "invalid": 2147483647 },
    { "name": "water_temp_c", "type": "i16", "scale": 0.01, "unit": "°C", "title": "Water temperature", "invalid": -32768 },
    { "name": "conductivity_ms_cm", "type": "u16", "scale": 0.002, "unit": "mS/cm", "title": "Conductivity", "invalid": 65535 },
    { "name": "wave_hs_m", "type": "u16", "scale": 0.001, "unit": "m", "title": "Significant wave height", "invalid": 65535 },
    { "name": "wave_tp_s", "type": "u8", "scale": 0.1, "unit": "s", "title": "Peak wave period", "invalid": 255 },
    { "name": "noise_low_db", "type": "u8", "scale": 0.5, "offset": -40, "unit": "dB", "title": "Noise, 63 to 250 Hz, against the quiet baseline", "invalid": 255 },
    { "name": "noise_mid_db", "type": "u8", "scale": 0.5, "offset": -40, "unit": "dB", "title": "Noise, 250 Hz to 1 kHz, against the quiet baseline", "invalid": 255 },
    { "name": "noise_high_db", "type": "u8", "scale": 0.5, "offset": -40, "unit": "dB", "title": "Noise, 1 to 4 kHz, against the quiet baseline", "invalid": 255 },
    { "name": "air_pressure_hpa", "type": "u16", "scale": 0.1, "unit": "hPa", "title": "Air pressure", "invalid": 65535 },
    { "name": "air_temp_c", "type": "i16", "scale": 0.01, "unit": "°C", "title": "Air temperature", "invalid": -32768 },
    { "name": "humidity_pct", "type": "u8", "scale": 0.5, "unit": "%", "title": "Relative humidity", "invalid": 255 },
    { "name": "hull_temp_c", "type": "i8", "unit": "°C", "title": "Temperature inside the hull", "invalid": -128 },
    { "name": "battery_v", "type": "u16", "scale": 0.001, "unit": "V", "title": "Battery voltage", "invalid": 65535 },
    { "name": "energy_j", "type": "u16", "scale": 0.001, "unit": "J", "title": "Energy used since the last report", "invalid": 65535 },
    { "name": "tilt_deg", "type": "u8", "scale": 0.5, "unit": "°", "title": "Mean tilt from upright", "invalid": 255 },
    { "name": "ice_timer_pct", "type": "u8", "unit": "%", "title": "Share of the freeze-in window for which the ice conditions have held", "invalid": 255 },
    { "name": "flags", "type": "u16", "title": "State (bits 0 and 1) and flags" },
    { "name": "backlog", "type": "u8", "title": "Reports waiting on board (255 = 255 or more)" },
    { "name": "o2_mg_l", "type": "u8", "scale": 0.1, "unit": "mg/L", "title": "Dissolved oxygen of the last winch cycle", "invalid": 255 }
  ],
  "states": ["NORMAL", "ICE", "SURVIVAL"],
  "flag_bits": {
    "leak": 2,
    "position_valid": 3,
    "time_valid": 4,
    "bench_timing": 5,
    "conductivity_doubtful": 6,
    "noise_doubtful": 7,
    "low_battery": 8,
    "icing_suspected": 9,
    "recovered": 10,
    "module_present": 11
  }
}$contract$::jsonb)
on conflict (version) do update set definition = excluded.definition;

comment on table private.contract is 'contract/report.v1.json and contract/report.v2.json of the repository: the one definition of the report.';

-- The install checks itself. Any failure undoes everything above.
do $check$
declare
  c_key constant bytea := '\x2b7e151628aed2a6abf7158809cf4f3c';
  -- The self-check report of the first migration (c_sample), packed by the buoy's own core with
  -- DS_REPORT_V2 1 and oxygen 8.3 mg/L (vector-drafts/portal_o2_v2/tools/make_v2_reference.c; the same
  -- program without DS_REPORT_V2 gives the first migration's c_frame byte for byte).
  c_frame_v2 constant bytea := '\x20010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000053d5c5f32cdd12c9d3';
  c_frame_v1 constant bytea := '\x10010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000000937f521d02ea16bc';
  v_back jsonb;
begin
  if substring(private.cmac(c_key, substring(c_frame_v2 from 1 for 42)) from 1 for 8) <> substring(c_frame_v2 from 43 for 8) then
    raise exception 'self-check: the tag of the version-2 reference frame does not match';
  end if;
  v_back := private.unpack(c_frame_v2);
  if v_back is null or (v_back ->> 'version')::integer <> 2 or (v_back ->> 'o2_mg_l')::numeric <> 8.3
     or (v_back ->> 'backlog')::integer <> 0 or (v_back ->> 'seq')::integer <> 1284
     or (v_back ->> 'water_temp_c')::numeric <> -1.2 or (v_back ->> 'lat')::numeric <> -68.6867
     or v_back ->> 'state' <> 'NORMAL' or not (v_back ->> 'position_valid')::boolean or (v_back ->> 'leak')::boolean then
    raise exception 'self-check: the version-2 reference frame unpacks differently: %', v_back;
  end if;
  if private.unpack(set_byte(c_frame_v2, 41, 255)) ->> 'o2_mg_l' is not null then
    raise exception 'self-check: oxygen 255 must mean "no value"';
  end if;
  v_back := private.unpack(c_frame_v1);
  if v_back is null or (v_back ->> 'version')::integer <> 1 or (v_back ->> 'seq')::integer <> 1284 or v_back ? 'o2_mg_l' then
    raise exception 'self-check: version 1 is no longer read as before: %', v_back;
  end if;
end
$check$;

commit;

notify pgrst, 'reload schema';

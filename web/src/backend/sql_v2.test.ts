// Contract version 2 (oxygen on the air). The second SQL file is pasted into Supabase after the first; these
// tests run both in an embedded Postgres (PGlite, with pgcrypto), as sql.test.ts does for the first, and check
// that the second installs and checks itself, holds contract/report.v2.json word for word, reads a version-2
// frame packed by the buoy's own core, takes it in through the same door as every report, and still reads
// version 1 as before.
import { readFileSync } from 'node:fs'
import { PGlite } from '@electric-sql/pglite'
import { pgcrypto } from '@electric-sql/pglite/contrib/pgcrypto'
import { beforeAll, describe, expect, it } from 'vitest'
import contractV2 from '../../../contract/report.v2.json'

const FIRST = readFileSync(new URL('../../../supabase/migrations/20261126160000_reports.sql', import.meta.url), 'utf8')
const SECOND = readFileSync(new URL('../../../supabase/migrations/20261217100000_report_v2_oxygen.sql', import.meta.url), 'utf8')
/** What Supabase has and a bare Postgres has not: its two roles for visitors. */
const LIKE_SUPABASE = 'create role anon nologin; create role authenticated nologin;'
/** The RFC 4493 example key, with which both reference frames are tagged (published, never a real buoy's key). */
const REFERENCE_KEY = '2b7e151628aed2a6abf7158809cf4f3c'
/** Packed by the buoy's own core with DS_REPORT_V2 1: the self-check report of the first file, oxygen 8.3 mg/L. */
const FRAME_V2 = '20010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000053d5c5f32cdd12c9d3'
/** The same report from the same program without DS_REPORT_V2: the first file's own reference frame. */
const FRAME_V1 = '10010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000000937f521d02ea16bc'

type Row = Record<string, unknown>
let db: PGlite
const one = async (sql: string, values: unknown[] = []): Promise<Row> => (await db.query<Row>(sql, values)).rows[0]!

beforeAll(async () => {
  db = await PGlite.create({ extensions: { pgcrypto } })
  await db.exec(LIKE_SUPABASE)
  await db.exec(FIRST)
  await db.exec(SECOND)
}, 120_000)

describe('the version-2 SQL that is pasted into Supabase after the first', () => {
  it('installs, checks itself, and can be run a second time', async () => {
    await db.exec(SECOND)
    expect((await one('select count(*)::int as versions from private.contract')).versions).toBe(2)
  }, 120_000)

  it('holds contract/report.v2.json of the repository, word for word', async () => {
    expect((await one('select definition from private.contract where version = 2')).definition).toEqual(contractV2)
  })

  it('reads the oxygen of a version-2 frame, and version 1 as before', async () => {
    const v2 = (await one("select private.unpack(decode($1, 'hex')) as report", [FRAME_V2])).report as Row
    expect(v2).toMatchObject({ version: 2, o2_mg_l: 8.3, backlog: 0, seq: 1284, water_temp_c: -1.2, state: 'NORMAL' })
    const none = (await one("select private.unpack(set_byte(decode($1, 'hex'), 41, 255)) as report", [FRAME_V2])).report as Row
    expect(none.o2_mg_l).toBeNull()
    const v1 = (await one("select private.unpack(decode($1, 'hex')) as report", [FRAME_V1])).report as Row
    expect(v1).toMatchObject({ version: 1, seq: 1284 })
    expect(v1).not.toHaveProperty('o2_mg_l')
  })

  it('takes a version-2 report in through public.ingest and hands it to the page with its oxygen', async () => {
    // For this test only, the made-up buoy is given the published example key of the reference frames.
    await db.exec(`delete from public.reports; delete from public.links;
      update private.buoy_keys set key = decode('${REFERENCE_KEY}', 'hex') where buoy = 1 and source = 'simulated';`)
    const answer = (await one('select public.ingest($1, $2, $3) as answer', [FRAME_V2, -97, 7.5])).answer as Row
    expect(answer).toMatchObject({ stored: true, source: 'simulated', seq: 1284 })
    const stream = (await one("select public.stream(1, 'simulated') as stream")).stream as { reports: { report: Row }[] }
    expect(stream.reports).toHaveLength(1)
    expect(stream.reports[0]!.report).toMatchObject({ version: 2, o2_mg_l: 8.3, tag_ok: true, raw: FRAME_V2 })
  })
})

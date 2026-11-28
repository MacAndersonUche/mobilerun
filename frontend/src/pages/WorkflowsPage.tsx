/** Workflows: named sets of dating apps, run once or on a schedule. */
import { useEffect, useState } from 'react';
import axios from 'axios';
import { getAuthToken, getBackendUrl } from '../config';
import DatingSchedules from '../components/DatingSchedules';

const DATING_APP_NAMES: Record<string, string> = {
  'com.takimi.android': 'Taimi',
  'com.bumble.app': 'Bumble',
  'co.yellw.yellowapp': 'Yubo',
  'com.badoo.mobile': 'Badoo',
  'com.affinityapps.blk': 'BLK',
  'com.tinder': 'Tinder',
  'enterprises.dating.boo': 'Boo',
  'social.breeze.breeze_app': 'Breeze',
  'com.getpure.pure': 'Pure',
  'com.threesome.swingers.threefun': '3Fun',
  'com.myyearbook.m': 'MeetMe',
  'com.hily.app': 'Hily',
  'co.hinge.app': 'Hinge',
  'com.taggedapp': 'Tagged',
  'com.facebook.katana': 'Facebook',
};

function appName(pkg: string): string {
  if (DATING_APP_NAMES[pkg]) return DATING_APP_NAMES[pkg];
  const parts = pkg
    .split('.')
    .filter((p) => p && !['app', 'android', 'mobile'].includes(p.toLowerCase()));
  const tail = parts[parts.length - 1] || pkg;
  return tail ? tail.charAt(0).toUpperCase() + tail.slice(1) : 'Unknown';
}

export default function WorkflowsPage() {
  const [deviceId, setDeviceId] = useState('');
  const [runCounts, setRunCounts] = useState<Record<string, number>>({});

  const authHeaders = () => ({
    Authorization: `Bearer ${getAuthToken()}`,
  });

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [devicesRes, countsRes] = await Promise.all([
          axios.get(`${getBackendUrl()}/api/devices`, { headers: authHeaders() }),
          axios
            .get(`${getBackendUrl()}/api/dating/run-counts`, {
              headers: authHeaders(),
            })
            .catch(() => ({ data: { counts: {} } })),
        ]);
        if (!alive) return;
        const list = (devicesRes.data || []) as Array<{
          device_id: string;
          connected?: boolean;
        }>;
        const online = list.find((d) => d.connected);
        setDeviceId((prev) => prev || online?.device_id || list[0]?.device_id || '');
        setRunCounts(countsRes.data?.counts || {});
      } catch {
        /* picker still works with empty device until user pairs */
      }
    };
    load();
    return () => {
      alive = false;
    };
  }, []);

  return (
    <div className="mr-page space-y-4 pb-24" data-testid="workflows-page">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Workflows</h1>
        <p className="text-sm text-mute">
          Save dating apps as a named workflow. Run once or repeat on a schedule.
        </p>
      </header>
      {!deviceId && (
        <p className="text-sm text-amber-200/90">
          Connect a phone in Devices before saving a workflow.
        </p>
      )}
      <DatingSchedules
        pageMode
        authHeaders={authHeaders}
        deviceId={deviceId}
        runCounts={runCounts}
        appName={appName}
      />
    </div>
  );
}

// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export type Cron = Record<string, string | number | null>;

export const cronFields = [
  ['second', '秒'], ['minute', '分'], ['hour', '时'], ['day', '日'], ['month', '月'], ['day_of_week', '周'],
] as const;

export const weekdays = [
  ['mon', '周一'], ['tue', '周二'], ['wed', '周三'], ['thu', '周四'],
  ['fri', '周五'], ['sat', '周六'], ['sun', '周日'],
] as const;

export const cycleOptions = [
  ['daily', '每天'], ['weekly', '每周'], ['monthly', '每月'], ['hourly', '每小时'],
  ['minuteInterval', '每隔几分钟'], ['hourInterval', '每隔几小时'],
  ['expression', '自定义 Cron'], ['fields', '高级时间字段'],
] as const;

export type Cycle = typeof cycleOptions[number][0];

export interface ScheduleFields {
  cycle: Cycle;
  hour: number;
  minute: number;
  weekday: string;
  day: number;
  minuteInterval: number;
  hourInterval: number;
  cron: Cron;
}

const defaults: ScheduleFields = {
  cycle: 'daily', hour: 2, minute: 0, weekday: 'mon', day: 1, minuteInterval: 15, hourInterval: 6, cron: {},
};

function integer(value: string | number | null | undefined, min: number, max: number) {
  if (!/^\d+$/.test(String(value ?? ''))) return undefined;
  const result = Number(value);
  return result >= min && result <= max ? result : undefined;
}

function interval(value: Cron[string] | undefined, max: number) {
  return typeof value === 'string' && value.startsWith('*/') ? integer(value.slice(2), 1, max) : undefined;
}

export function scheduleFields(cron?: Cron): ScheduleFields {
  if (!cron) return defaults;
  if (cron.expression) return { ...defaults, cycle: 'expression', cron };

  const { hour, minute, day, day_of_week: weekday } = cron;
  const usesExtraFields = Object.entries(cron).some(([key, value]) =>
    value != null && !['hour', 'minute', 'day', 'day_of_week'].includes(key),
  );
  const dateUnrestricted = day == null || day === '*';
  const weekUnrestricted = weekday == null || weekday === '*';
  const exactMinute = integer(minute, 0, 59);
  const exactHour = integer(hour, 0, 23);
  const intervalMinutes = interval(minute, 59);
  const intervalHours = interval(hour, 23);
  if (!usesExtraFields) {
    if (dateUnrestricted && weekUnrestricted) {
      if (hour === '*' && intervalMinutes !== undefined) {
        return { ...defaults, cycle: 'minuteInterval', minuteInterval: intervalMinutes, cron };
      }
      if (exactMinute !== undefined && intervalHours !== undefined) {
        return { ...defaults, cycle: 'hourInterval', hourInterval: intervalHours, minute: exactMinute, cron };
      }
      if (hour === '*' && exactMinute !== undefined) {
        return { ...defaults, cycle: 'hourly', minute: exactMinute, cron };
      }
    }
    if (exactHour !== undefined && exactMinute !== undefined) {
      const time = { ...defaults, hour: exactHour, minute: exactMinute, cron };
      if (dateUnrestricted && weekUnrestricted) return time;
      if (dateUnrestricted && typeof weekday === 'string' && weekdays.some(([key]) => key === weekday)) {
        return { ...time, cycle: 'weekly', weekday };
      }
      const monthDay = integer(day, 1, 31);
      if (weekUnrestricted && monthDay !== undefined) return { ...time, cycle: 'monthly', day: monthDay };
    }
  }
  return { ...defaults, cycle: 'fields', cron };
}

export function scheduleCron(values: ScheduleFields): Cron {
  const time = { hour: String(values.hour), minute: String(values.minute) };
  switch (values.cycle) {
    case 'daily': return time;
    case 'weekly': return { ...time, day_of_week: values.weekday };
    case 'monthly': return { ...time, day: String(values.day) };
    case 'hourly': return { hour: '*', minute: time.minute };
    case 'minuteInterval': return { hour: '*', minute: `*/${values.minuteInterval}` };
    case 'hourInterval': return { hour: `*/${values.hourInterval}`, minute: time.minute };
    case 'expression': return { expression: String(values.cron?.expression ?? '').trim() };
    case 'fields': return Object.fromEntries(cronFields.flatMap(([key]) => {
      const value = String(values.cron?.[key] ?? '').trim();
      return value ? [[key, value]] : [];
    }));
  }
}

function pad(value: number) {
  return String(value).padStart(2, '0');
}

export function scheduleLabel(cron?: Cron) {
  if (!cron || !Object.keys(cron).length) return '未设置周期';
  const { cycle, hour, minute, weekday, day, minuteInterval, hourInterval } = scheduleFields(cron);
  const time = `${pad(hour)}:${pad(minute)}`;
  switch (cycle) {
    case 'daily': return `每天 ${time}`;
    case 'weekly': return `每周${weekdays.find(([key]) => key === weekday)?.[1].slice(1)} ${time}`;
    case 'monthly': return `每月 ${day} 日 ${time}`;
    case 'hourly': return `每小时第 ${pad(minute)} 分钟`;
    case 'minuteInterval': return `每小时从整点起，每 ${minuteInterval} 分钟`;
    case 'hourInterval': return `每天从 0 点起，每 ${hourInterval} 小时的第 ${pad(minute)} 分钟`;
    case 'expression': return `Cron ${cron.expression}`;
    case 'fields': return cronFields.flatMap(([key, label]) =>
      cron[key] != null ? [`${label} ${cron[key]}`] : [],
    ).join(' · ') || '高级时间字段';
  }
}

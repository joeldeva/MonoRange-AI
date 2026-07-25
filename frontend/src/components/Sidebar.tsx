/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React from 'react';
import { ActiveScreen } from '../types';
import { Video, Target, LineChart, Gauge, Settings, Shield, Wifi, WifiOff } from 'lucide-react';

interface SidebarProps {
  activeScreen: ActiveScreen;
  setActiveScreen: (screen: ActiveScreen) => void;
  systemStatus: 'connected' | 'disconnected';
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeScreen,
  setActiveScreen,
  systemStatus,
}) => {
  const navItems = [
    { id: 'live' as ActiveScreen, icon: Video, label: 'Live Estimation', tooltip: 'Live Feed & Estimation' },
    { id: 'calibration' as ActiveScreen, icon: Target, label: 'Calibration', tooltip: 'Sequence Calibration' },
    { id: 'analytics' as ActiveScreen, icon: LineChart, label: 'Accuracy Lab', tooltip: 'Ground-Truth Analytics' },
    { id: 'performance' as ActiveScreen, icon: Gauge, label: 'Performance', tooltip: 'Telemetry & Profiling' },
    { id: 'settings' as ActiveScreen, icon: Settings, label: 'Settings', tooltip: 'Engine Settings' },
  ];

  return (
    <nav
      aria-label="Primary navigation"
      className="fixed bottom-3 left-1/2 z-50 flex h-16 w-[calc(100%-1.5rem)] -translate-x-1/2 flex-row items-center justify-between rounded-2xl border border-white/10 bg-[#0A0A0A]/95 px-3 py-2 shadow-[0_0_24px_rgba(197,160,89,0.06)] backdrop-blur-xl md:bottom-auto md:left-6 md:top-1/2 md:h-[80vh] md:w-16 md:-translate-x-0 md:-translate-y-1/2 md:flex-col md:rounded-[32px] md:px-0 md:py-6"
    >
      {/* Upper Section */}
      <div className="flex flex-1 flex-row justify-around gap-1 md:w-full md:flex-none md:flex-col md:gap-5 md:items-center">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeScreen === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setActiveScreen(item.id)}
              className={`relative group w-10 h-10 flex items-center justify-center rounded-2xl transition-all duration-300 ${
                isActive
                  ? 'bg-[#C5A059]/15 text-[#C5A059] border border-[#C5A059]/35 shadow-[0_0_15px_rgba(197,160,89,0.25)]'
                  : 'text-[#888888] hover:text-[#F5F5F5] hover:bg-white/5'
              }`}
              title={item.label}
              aria-label={item.label}
              aria-current={isActive ? 'page' : undefined}
            >
              <Icon className="w-5 h-5" />
              
              {/* Tooltip on Hover */}
              <div className="absolute left-16 hidden px-3 py-1.5 bg-[#0A0A0A] border border-white/10 rounded shadow-xl text-xs font-medium text-[#F5F5F5] opacity-0 invisible group-hover:opacity-100 group-hover:visible group-focus-visible:opacity-100 group-focus-visible:visible transition-all duration-200 whitespace-nowrap z-50 md:block">
                {item.tooltip}
              </div>
            </button>
          );
        })}
      </div>

      {/* Lower Section */}
      <div className="hidden flex-col gap-4 items-center md:flex">
        {/* Local Privacy */}
        <div className="relative group w-10 h-10 flex items-center justify-center rounded-2xl text-[#888888] hover:text-[#F5F5F5] hover:bg-white/5 transition-colors" aria-label="Processing remains local">
          <Shield className="w-5 h-5 text-[#888888]" />
          
          <div className="absolute left-16 px-3 py-1.5 bg-[#0A0A0A] border border-white/10 rounded shadow-xl text-xs font-medium text-[#F5F5F5] opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-200 whitespace-nowrap z-50">
            Local Security Active
          </div>
        </div>

        {/* System Status dot */}
        <div className="relative group flex items-center justify-center w-10 h-10">
          {systemStatus === 'connected' ? (
            <Wifi className="h-4 w-4 text-emerald-300" aria-hidden="true" />
          ) : (
            <WifiOff className="h-4 w-4 text-white/45" aria-hidden="true" />
          )}

          <div className="absolute left-16 px-3 py-1.5 bg-[#0A0A0A] border border-white/10 rounded shadow-xl text-xs font-medium text-[#F5F5F5] opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-200 whitespace-nowrap z-50">
            {systemStatus === 'connected' ? 'Connected' : 'Offline'}
          </div>
        </div>
      </div>
    </nav>
  );
};

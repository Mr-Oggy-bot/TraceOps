import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests',workers:1,timeout:90000,retries:0,reporter:'list',
 use:{baseURL:process.env.UI_URL || 'http://ui:3000',browserName:'chromium',trace:'off',screenshot:'off',video:'off'}});

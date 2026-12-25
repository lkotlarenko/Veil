/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Units and what they are worth. Every number here is exact by definition, except for the average month and year.

import { t } from '../../kit/i18n.js';
import { add, divide, multiply, read, subtract, whole } from './exact.js';

/**
 * ``worth`` says how much of the first unit of the group one of these is. ``zero`` is where the scale starts, for temperatures.
 * @typedef {{ id: string, name: string, worth: string, zero?: string }} Unit
 * @typedef {{ id: string, name: string, start: string, units: Unit[] }} Group
 */

/** @param {[string, string, string, string?][]} list @returns {Unit[]} */
const units = list => list.map(([id, name, worth, zero]) => ({ id, name, worth, zero }));

/** @type {Group[]} */
export const GROUPS = [
  { id: 'length', name: t('Length'), start: 'm', units: units([
    ['mm', t('Millimetres'), '0.001'], ['cm', t('Centimetres'), '0.01'], ['m', t('Metres'), '1'], ['km', t('Kilometres'), '1000'],
    ['in', t('Inches'), '0.0254'], ['ft', t('Feet'), '0.3048'], ['yd', t('Yards'), '0.9144'], ['mi', t('Miles'), '1609.344'], ['nmi', t('Nautical miles'), '1852']]) },
  { id: 'weight', name: t('Weight'), start: 'kg', units: units([
    ['mg', t('Milligrams'), '0.000001'], ['g', t('Grams'), '0.001'], ['kg', t('Kilograms'), '1'], ['t', t('Tonnes'), '1000'],
    ['oz', t('Ounces'), '0.028349523125'], ['lb', t('Pounds'), '0.45359237'], ['st', t('Stones'), '6.35029318'], ['ton', t('Short tons (US)'), '907.18474']]) },
  { id: 'temperature', name: t('Temperature'), start: 'C', units: units([
    ['C', t('°C, Celsius'), '1', '0'], ['F', t('°F, Fahrenheit'), '5/9', '-160/9'], ['K', t('K, Kelvin'), '1', '-273.15']]) },
  { id: 'volume', name: t('Volume and kitchen'), start: 'l', units: units([
    ['ml', t('Millilitres'), '0.001'], ['cl', t('Centilitres'), '0.01'], ['l', t('Litres'), '1'], ['m3', t('Cubic metres'), '1000'],
    ['tsp', t('Teaspoons (5 ml)'), '0.005'], ['tbsp', t('Tablespoons (15 ml)'), '0.015'], ['cup', t('Cups (250 ml)'), '0.25'],
    ['uscup', t('Cups (US)'), '0.2365882365'], ['usfloz', t('Fluid ounces (US)'), '0.0295735295625'], ['uspt', t('Pints (US)'), '0.473176473'], ['usgal', t('Gallons (US)'), '3.785411784'],
    ['ukfloz', t('Fluid ounces (UK)'), '0.0284130625'], ['ukpt', t('Pints (UK)'), '0.56826125'], ['ukgal', t('Gallons (UK)'), '4.54609']]) },
  { id: 'area', name: t('Area'), start: 'm2', units: units([
    ['cm2', t('Square centimetres'), '0.0001'], ['m2', t('Square metres'), '1'], ['ha', t('Hectares'), '10000'], ['km2', t('Square kilometres'), '1000000'],
    ['in2', t('Square inches'), '0.00064516'], ['ft2', t('Square feet'), '0.09290304'], ['ac', t('Acres'), '4046.8564224'], ['mi2', t('Square miles'), '2589988.110336']]) },
  { id: 'speed', name: t('Speed'), start: 'kmh', units: units([
    ['ms', t('Metres per second'), '1'], ['kmh', t('Kilometres per hour'), '5/18'], ['mph', t('Miles per hour'), '0.44704'], ['kn', t('Knots'), '463/900'], ['fts', t('Feet per second'), '0.3048']]) },
  { id: 'time', name: t('Duration'), start: 'h', units: units([
    ['msec', t('Milliseconds'), '0.001'], ['s', t('Seconds'), '1'], ['min', t('Minutes'), '60'], ['h', t('Hours'), '3600'], ['d', t('Days'), '86400'], ['w', t('Weeks'), '604800'],
    ['mo', t('Months (average)'), '2629746'], ['y', t('Years (average)'), '31556952']]) },
  { id: 'data', name: t('Storage'), start: 'GB', units: units([
    ['bit', t('Bits'), '0.125'], ['B', t('Bytes'), '1'], ['kB', t('Kilobytes (kB, 1000)'), '1000'], ['MB', t('Megabytes (MB, 1000²)'), '1000000'], ['GB', t('Gigabytes (GB, 1000³)'), '1000000000'], ['TB', t('Terabytes (TB, 1000⁴)'), '1000000000000'],
    [t('KiB'), t('Kibibytes (KiB, 1024)'), '1024'], [t('MiB'), t('Mebibytes (MiB, 1024²)'), '1048576'], [t('GiB'), t('Gibibytes (GiB, 1024³)'), '1073741824'], [t('TiB'), t('Tebibytes (TiB, 1024⁴)'), '1099511627776'],
    [t('Mbit'), t('Megabits (Mbit)'), '125000'], [t('Gbit'), t('Gigabits (Gbit)'), '125000000']]) },
];

/** @param {string} text such as 5/9 or -273.15 */
function exact(text) {
  const [top, bottom = '1'] = text.replace('-', '').split('/');
  const value = divide(read(top), read(bottom));
  return text.startsWith('-') ? subtract(whole(0), value) : value;
}

/** @param {import('./exact.js').Num} value @param {Unit} from @param {Unit} to */
export function convert(value, from, to) {
  const base = add(multiply(value, exact(from.worth)), exact(from.zero || '0'));
  return divide(subtract(base, exact(to.zero || '0')), exact(to.worth));
}

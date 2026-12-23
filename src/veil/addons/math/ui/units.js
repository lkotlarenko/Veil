/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Units and what they are worth. Every number here is exact by definition, except for the average month and year.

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
  { id: 'length', name: 'Length', start: 'm', units: units([
    ['mm', 'Millimetres', '0.001'], ['cm', 'Centimetres', '0.01'], ['m', 'Metres', '1'], ['km', 'Kilometres', '1000'],
    ['in', 'Inches', '0.0254'], ['ft', 'Feet', '0.3048'], ['yd', 'Yards', '0.9144'], ['mi', 'Miles', '1609.344'], ['nmi', 'Nautical miles', '1852']]) },
  { id: 'weight', name: 'Weight', start: 'kg', units: units([
    ['mg', 'Milligrams', '0.000001'], ['g', 'Grams', '0.001'], ['kg', 'Kilograms', '1'], ['t', 'Tonnes', '1000'],
    ['oz', 'Ounces', '0.028349523125'], ['lb', 'Pounds', '0.45359237'], ['st', 'Stones', '6.35029318'], ['ton', 'Short tons (US)', '907.18474']]) },
  { id: 'temperature', name: 'Temperature', start: 'C', units: units([
    ['C', '°C, Celsius', '1', '0'], ['F', '°F, Fahrenheit', '5/9', '-160/9'], ['K', 'K, Kelvin', '1', '-273.15']]) },
  { id: 'volume', name: 'Volume and kitchen', start: 'l', units: units([
    ['ml', 'Millilitres', '0.001'], ['cl', 'Centilitres', '0.01'], ['l', 'Litres', '1'], ['m3', 'Cubic metres', '1000'],
    ['tsp', 'Teaspoons (5 ml)', '0.005'], ['tbsp', 'Tablespoons (15 ml)', '0.015'], ['cup', 'Cups (250 ml)', '0.25'],
    ['uscup', 'Cups (US)', '0.2365882365'], ['usfloz', 'Fluid ounces (US)', '0.0295735295625'], ['uspt', 'Pints (US)', '0.473176473'], ['usgal', 'Gallons (US)', '3.785411784'],
    ['ukfloz', 'Fluid ounces (UK)', '0.0284130625'], ['ukpt', 'Pints (UK)', '0.56826125'], ['ukgal', 'Gallons (UK)', '4.54609']]) },
  { id: 'area', name: 'Area', start: 'm2', units: units([
    ['cm2', 'Square centimetres', '0.0001'], ['m2', 'Square metres', '1'], ['ha', 'Hectares', '10000'], ['km2', 'Square kilometres', '1000000'],
    ['in2', 'Square inches', '0.00064516'], ['ft2', 'Square feet', '0.09290304'], ['ac', 'Acres', '4046.8564224'], ['mi2', 'Square miles', '2589988.110336']]) },
  { id: 'speed', name: 'Speed', start: 'kmh', units: units([
    ['ms', 'Metres per second', '1'], ['kmh', 'Kilometres per hour', '5/18'], ['mph', 'Miles per hour', '0.44704'], ['kn', 'Knots', '463/900'], ['fts', 'Feet per second', '0.3048']]) },
  { id: 'time', name: 'Time', start: 'h', units: units([
    ['msec', 'Milliseconds', '0.001'], ['s', 'Seconds', '1'], ['min', 'Minutes', '60'], ['h', 'Hours', '3600'], ['d', 'Days', '86400'], ['w', 'Weeks', '604800'],
    ['mo', 'Months (average)', '2629746'], ['y', 'Years (average)', '31556952']]) },
  { id: 'data', name: 'Storage', start: 'GB', units: units([
    ['bit', 'Bits', '0.125'], ['B', 'Bytes', '1'], ['kB', 'Kilobytes (kB, 1000)', '1000'], ['MB', 'Megabytes (MB, 1000²)', '1000000'], ['GB', 'Gigabytes (GB, 1000³)', '1000000000'], ['TB', 'Terabytes (TB, 1000⁴)', '1000000000000'],
    ['KiB', 'Kibibytes (KiB, 1024)', '1024'], ['MiB', 'Mebibytes (MiB, 1024²)', '1048576'], ['GiB', 'Gibibytes (GiB, 1024³)', '1073741824'], ['TiB', 'Tebibytes (TiB, 1024⁴)', '1099511627776'],
    ['Mbit', 'Megabits (Mbit)', '125000'], ['Gbit', 'Gigabits (Gbit)', '125000000']]) },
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

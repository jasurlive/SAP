// page icons by name; the backend accepts exactly these names (back/apps/builder/models.py ICONS)
import type { ReactNode } from 'react'
import {
  FiBox, FiBriefcase, FiCalendar, FiClipboard, FiDatabase, FiDollarSign, FiFileText, FiFlag, FiGrid,
  FiHome, FiLayers, FiMap, FiPackage, FiPhone, FiShoppingCart, FiTag, FiTool, FiTruck, FiUser, FiUsers,
} from 'react-icons/fi'

const ICONS: Record<string, ReactNode> = {
  grid: <FiGrid />,
  box: <FiBox />,
  users: <FiUsers />,
  user: <FiUser />,
  cart: <FiShoppingCart />,
  truck: <FiTruck />,
  file: <FiFileText />,
  clipboard: <FiClipboard />,
  briefcase: <FiBriefcase />,
  dollar: <FiDollarSign />,
  calendar: <FiCalendar />,
  tool: <FiTool />,
  package: <FiPackage />,
  database: <FiDatabase />,
  layers: <FiLayers />,
  home: <FiHome />,
  flag: <FiFlag />,
  tag: <FiTag />,
  map: <FiMap />,
  phone: <FiPhone />,
}

export const pageIcon = (name: string) => ICONS[name] ?? ICONS.grid

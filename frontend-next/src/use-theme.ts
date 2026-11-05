import {useEffect,useState} from 'react'
export type Theme='system'|'light'|'dark'
export function normalizeTheme(value:string|null):Theme{return value==='light'||value==='dark'?value:'system'}
export function resolveTheme(theme:Theme,systemDark:boolean){return theme==='system'?(systemDark?'dark':'light'):theme}
export function useTheme(){
 const [theme,setTheme]=useState<Theme>(()=>{try{return normalizeTheme(localStorage.getItem('next-theme'))}catch{return 'system'}})
 const [systemDark,setSystemDark]=useState(()=>matchMedia('(prefers-color-scheme: dark)').matches)
 const resolvedTheme=resolveTheme(theme,systemDark)
 useEffect(()=>{const media=matchMedia('(prefers-color-scheme: dark)'),sync=()=>setSystemDark(media.matches);sync();media.addEventListener('change',sync);return()=>media.removeEventListener('change',sync)},[])
 useEffect(()=>{document.documentElement.dataset.theme=resolvedTheme;try{localStorage.setItem('next-theme',theme)}catch{}},[theme,resolvedTheme])
 return {theme,resolvedTheme,toggleTheme:()=>setTheme(resolvedTheme==='dark'?'light':'dark')}
}

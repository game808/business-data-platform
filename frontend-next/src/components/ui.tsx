import * as React from 'react'
import * as TooltipPrimitive from '@radix-ui/react-tooltip'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import { cva, type VariantProps } from 'class-variance-authority'
import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { X } from 'lucide-react'
export function cn(...values:ClassValue[]){return twMerge(clsx(values))}
const buttonVariants=cva('button',{variants:{variant:{default:'button-primary',outline:'button-outline',ghost:'button-ghost'}},defaultVariants:{variant:'default'}})
export function Button({className,variant,...props}:React.ButtonHTMLAttributes<HTMLButtonElement>&VariantProps<typeof buttonVariants>){return <button className={cn(buttonVariants({variant}),className)} {...props}/>}
export function IconButton({className,...props}:React.ComponentProps<typeof Button>&{'aria-label':string}){return <Button className={cn('button-icon',className)} {...props}/>}
export function Card({className,...props}:React.HTMLAttributes<HTMLElement>){return <section className={cn('card',className)} {...props}/>}
export function Tooltip({label,children}:{label:string,children:React.ReactNode}){return <TooltipPrimitive.Root><TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger><TooltipPrimitive.Portal><TooltipPrimitive.Content side="right" sideOffset={10} className="tooltip">{label}<TooltipPrimitive.Arrow/></TooltipPrimitive.Content></TooltipPrimitive.Portal></TooltipPrimitive.Root>}
export const TooltipProvider=TooltipPrimitive.Provider
export function Tabs({value,onValueChange,items,label='业务视图'}:{value:string,onValueChange:(v:string)=>void,items:{value:string,label:string}[],label?:string}){
 return <div className="tabs" role="group" aria-label={label}>{items.map(item=>{
  const active=item.value===value
  return <button key={item.value} type="button" className="tab" data-state={active?'active':undefined} aria-pressed={active} onClick={()=>{if(!active)onValueChange(item.value)}}>{item.label}</button>
 })}</div>
}
export function Modal({open,onOpenChange,title,description,children,className}:{open:boolean,onOpenChange:(v:boolean)=>void,title:string,description:string,children:React.ReactNode,className?:string}){return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}><DialogPrimitive.Portal><DialogPrimitive.Overlay className="modal-overlay"/><DialogPrimitive.Content className={cn("modal",className)}><div className="modal-heading"><DialogPrimitive.Title>{title}</DialogPrimitive.Title><DialogPrimitive.Close asChild><IconButton variant="ghost" aria-label="关闭"><X size={18}/></IconButton></DialogPrimitive.Close></div><DialogPrimitive.Description>{description}</DialogPrimitive.Description>{children}</DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>}

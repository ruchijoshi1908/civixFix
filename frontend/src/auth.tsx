import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import type { AuthUser, CitizenOtpRequestResponse, DemoRole } from "./types";

type RegisterPayload={name:string;email:string;phone?:string;password:string};
type Value={
  user:AuthUser|null;
  loading:boolean;
  demo:boolean;
  login:(email:string,password:string,expectedRole?:AuthUser["role"])=>Promise<AuthUser>;
  register:(payload:RegisterPayload)=>Promise<AuthUser>;
  requestCitizenOtp:(payload:{phone:string;name?:string;email?:string;language?:string})=>Promise<CitizenOtpRequestResponse>;
  verifyCitizenOtp:(phone:string,otp:string)=>Promise<AuthUser>;
  startDemo:(role:DemoRole)=>Promise<AuthUser>;
  switchDemoRole:(role:DemoRole)=>Promise<AuthUser>;
  logout:()=>void;
};
const Context=createContext<Value|null>(null);
function save(user:AuthUser,token:string,isDemo=false){localStorage.setItem("civicfix_token",token);localStorage.setItem("civicfix_user",JSON.stringify(user));if(isDemo)localStorage.setItem("civicfix_demo","true");else localStorage.removeItem("civicfix_demo");}

export function AuthProvider({children}:{children:ReactNode}){
  const [user,setUser]=useState<AuthUser|null>(null);
  const [loading,setLoading]=useState(true);
  const [demo,setDemo]=useState(false);
  useEffect(()=>{
    const token=localStorage.getItem("civicfix_token");
    if(!token){setLoading(false);return;}
    api.getMe().then((current)=>{setUser(current);setDemo(localStorage.getItem("civicfix_demo")==="true");}).catch(()=>{localStorage.removeItem("civicfix_token");localStorage.removeItem("civicfix_user");localStorage.removeItem("civicfix_demo");setUser(null);setDemo(false);}).finally(()=>setLoading(false));
  },[]);
  const value=useMemo<Value>(()=>({
    user,loading,demo,
    async login(email,password,expectedRole){const result=await api.login(email,password);if(expectedRole&&result.user.role!==expectedRole){const roleName=expectedRole==="field_officer"?"field officer":expectedRole;throw new Error(`This account does not have ${roleName} access.`);}save(result.user,result.access_token,Boolean(result.demo_mode));setUser(result.user);setDemo(Boolean(result.demo_mode));return result.user;},
    async register(payload){const result=await api.register(payload);save(result.user,result.access_token,Boolean(result.demo_mode));setUser(result.user);setDemo(Boolean(result.demo_mode));return result.user;},
    requestCitizenOtp(payload){return api.requestCitizenOtp(payload);},
    async verifyCitizenOtp(phone,otp){const result=await api.verifyCitizenOtp(phone,otp);save(result.user,result.access_token,Boolean(result.demo_mode));setUser(result.user);setDemo(Boolean(result.demo_mode));return result.user;},
    async startDemo(role){const result=await api.startDemo(role);save(result.user,result.access_token,true);setUser(result.user);setDemo(true);return result.user;},
    async switchDemoRole(role){const result=await api.switchDemoRole(role);save(result.user,result.access_token,true);setUser(result.user);setDemo(true);return result.user;},
    logout(){localStorage.removeItem("civicfix_token");localStorage.removeItem("civicfix_user");localStorage.removeItem("civicfix_demo");setUser(null);setDemo(false);},
  }),[user,loading,demo]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
export function useAuth(){const value=useContext(Context);if(!value)throw new Error("useAuth must be used inside AuthProvider");return value;}

"""Render the supplied cloak's actual textured mesh on a worker-owned GPU context."""
from functools import lru_cache
from pathlib import Path
import threading

import cv2
import numpy as np

MESH_ASSET = Path(__file__).resolve().parent/"assets"/"mystic-cloak-mesh.npz"
_local = threading.local()


@lru_cache(maxsize=1)
def mesh_data():
    with np.load(MESH_ASSET, allow_pickle=False) as data:
        return {key: data[key].copy() for key in data.files}


VERTEX = """
#version 330
in vec3 position;
in vec3 normal;
in vec2 uv;
uniform vec2 viewport;
uniform vec2 shoulder_center;
uniform vec2 shoulder_axis;
uniform float span;
uniform vec4 fit; // neck width, rise, offset, shoulder lift
uniform vec2 torso; // torso width and cape length
uniform float elapsed;
uniform float direction;
out vec2 texcoord;
out vec3 cloth_normal;
out float cloth_depth;
out vec2 body_coord;
void main() {
    float neck = -fit.y+.05;
    float top = neck-fit.x*.75;
    float seam = -fit.w;
    float y = position.y;
    float depth;
    float width;
    float center;
    if (y >= 1.65) {
        float t = clamp((y-1.65)/.14,0.,1.);
        depth = mix(neck,top,t);
        width = fit.x/.16;
        center = fit.z;
    } else if (y >= 1.50) {
        float t = (y-1.50)/.15;
        depth = mix(seam,neck,t);
        width = mix(1./.54,fit.x/.16,t);
        center = mix(0.,fit.z,t);
    } else {
        float t = clamp((1.50-y)/1.38,0.,1.);
        depth = mix(seam,torso.y,t);
        width = mix(1./.54,max(1.2,torso.x*1.12)/.88,t);
        center = 0.;
    }
    float hem = pow(clamp((1.5-y)/1.38,0.,1.),1.8);
    float x = position.x*width+center;
    x += sin(y*7.-elapsed*5.8)*hem*.018+direction*hem*.12;
    vec2 down = vec2(-shoulder_axis.y,shoulder_axis.x);
    vec2 pixel = shoulder_center+span*(shoulder_axis*x+down*depth);
    gl_Position = vec4(pixel.x/viewport.x*2.-1.,1.-pixel.y/viewport.y*2.,-position.z*.65,1.);
    texcoord = uv;
    cloth_normal = normal;
    cloth_depth = position.z;
    body_coord = vec2(x,depth);
}
"""

FRAGMENT = """
#version 330
uniform sampler2D fabric;
uniform sampler2D owner_mask;
uniform sampler2D hand_mask;
uniform vec2 viewport;
uniform vec4 fit;
uniform vec4 face_box;
in vec2 texcoord;
in vec3 cloth_normal;
in float cloth_depth;
in vec2 body_coord;
out vec4 color;
void main() {
    vec2 camera_uv = vec2(gl_FragCoord.x/viewport.x,1.-gl_FragCoord.y/viewport.y);
    if (texture(hand_mask,camera_uv).r > .2) discard;
    float owner = texture(owner_mask,camera_uv).r;
    vec2 pixel = camera_uv*viewport;
    vec2 face_center = (face_box.xy+face_box.zw)*.5;
    vec2 face_radius = max(vec2(1.),(face_box.zw-face_box.xy)*.53);
    vec2 face_offset = (pixel-face_center)/face_radius;
    if (face_box.z > face_box.x && dot(face_offset,face_offset) < 1.15) discard;
    if (owner > .25) {
        float x = body_coord.x-fit.z;
        float y = body_coord.y;
        float surface;
        if (y < -fit.y-fit.x*.18) {
            // The live face is always in front of the tall collar. Its sides
            // use a curved surface, so the actual collar can wrap the neck.
            float t = abs(x)/max(.13,fit.x*.72);
            surface = .42*sqrt(max(0.,1.-t*t));
        } else if (y < -fit.y+.07) {
            float t = abs(x)/max(.09,fit.x*.5);
            surface = .07*sqrt(max(0.,1.-t*t))-.08;
        } else {
            float t = abs(body_coord.x)/.62;
            surface = .02-.30*t*t;
        }
        if (cloth_depth < surface) discard;
    }
    vec3 n = normalize(cloth_normal);
    float light = .78+.30*abs(dot(n,normalize(vec3(-.3,.45,.84))));
    vec3 rgb = texture(fabric,texcoord).rgb*light*vec3(.94,.98,1.12);
    color = vec4(rgb,1.);
}
"""

POST_VERTEX = """
#version 330
void main() {
    vec2 vertices[3]=vec2[3](vec2(-1.,-1.),vec2(3.,-1.),vec2(-1.,3.));
    gl_Position=vec4(vertices[gl_VertexID],0.,1.);
}
"""

BEND_FRAGMENT = """
#version 330
uniform sampler2D base_image;
uniform sampler2D wearer_image;
uniform sampler2D wearer_mask;
uniform vec2 viewport;
uniform vec4 body_box;
uniform vec4 region;
uniform vec2 portal_center;
uniform float progress;
uniform float direction;
out vec4 color;
float ease(float a,float b,float x) {float t=clamp((x-a)/(b-a),0.,1.);return t*t*(3.-2.*t);}
void main() {
    vec2 pixel=vec2(gl_FragCoord.x,viewport.y-gl_FragCoord.y)-.5;
    vec2 uv=(pixel+.5)/viewport;
    vec3 base=texture(base_image,uv).rgb;
    if (any(lessThan(pixel,region.xy)) || any(greaterThanEqual(pixel,region.xy+region.zw))) {
        color=vec4(base,1.);return;
    }
    float pull=ease(.18,.88,progress);
    vec2 source=body_box.xy+body_box.zw*vec2(.5,.49);
    vec2 target=mix(source,portal_center,pull);
    float scale=max(.22,1.-.80*ease(.54,.90,progress));
    vec2 relative=pixel-target;
    float vertical=clamp(relative.y/max(1.,body_box.w*scale)+.5,0.,1.);
    float torso=sin(3.14159265359*vertical);
    float front=clamp(.5+direction*relative.x/max(1.,body_box.z*scale),0.,1.);
    float bend=pull*ease(.22,.72,progress);
    vec2 mapped=source+relative/scale;
    mapped.x-=(portal_center.x-source.x)*bend*(.28+.52*front+.34*torso);
    mapped.y+=direction*body_box.w*.17*bend*torso*sin(relative.x/max(1.,body_box.z*scale)*3.14159265359);
    vec2 sample_uv=(mapped+.5)/viewport;
    float alpha=texture(wearer_mask,sample_uv).r*(1.-ease(.65,.95,progress));
    if (any(lessThan(mapped,region.xy)) || any(greaterThanEqual(mapped,region.xy+region.zw))) alpha=0.;
    color=vec4(mix(base,texture(wearer_image,sample_uv).rgb,alpha),1.);
}
"""


class CloakMeshRenderer:
    def __init__(self):
        import moderngl
        self.gl = moderngl
        self.context = moderngl.create_standalone_context(require=330)
        self.backend = self.context.info["GL_RENDERER"]
        self.program = self.context.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.bend_program = self.context.program(vertex_shader=POST_VERTEX,fragment_shader=BEND_FRAGMENT)
        self.bend_vao = self.context.vertex_array(self.bend_program,[])
        self.bend_program['base_image']=0
        self.bend_program['wearer_image']=1
        self.bend_program['wearer_mask']=2
        data = mesh_data()
        vertices = np.column_stack((data['vertices'], data['normals'], data['uv'])).astype('f4')
        self.vertex = self.context.buffer(vertices.tobytes())
        self.index = self.context.buffer(data['indices'].tobytes())
        self.vao = self.context.vertex_array(self.program,
            [(self.vertex, '3f 3f 2f', 'position', 'normal', 'uv')], self.index, index_element_size=4)
        image = data['texture']
        self.fabric = self.context.texture((image.shape[1], image.shape[0]), 3, image.tobytes())
        self.fabric.build_mipmaps()
        self.program['fabric'] = 0
        self.program['owner_mask'] = 1
        self.program['hand_mask'] = 2
        self.size = None
        self.resources = []

    def resize(self, size):
        if self.size == size:
            return
        for resource in self.resources:
            resource.release()
        self.color = self.context.texture(size, 4)
        self.depth = self.context.depth_renderbuffer(size)
        self.framebuffer = self.context.framebuffer([self.color], self.depth)
        self.mask = self.context.texture(size, 1, dtype='f1')
        self.hands = self.context.texture(size, 1, dtype='f1')
        self.base_image = self.context.texture(size,3)
        self.wearer_image = self.context.texture(size,3)
        for texture in (self.base_image,self.wearer_image,self.mask):
            texture.repeat_x=texture.repeat_y=False
        self.resources = [self.framebuffer, self.color, self.depth, self.mask, self.hands,self.base_image,self.wearer_image]
        self.size = size

    def close(self):
        for resource in self.resources:
            resource.release()
        for resource in (self.vao,self.vertex,self.index,self.fabric,self.program,self.bend_vao,self.bend_program):
            resource.release()
        self.context.release()

    def render(self, mask, left, right, profile, elapsed, direction=0, hand_mask=None, face_box=None):
        height, width = mask.shape
        self.resize((width, height))
        self.mask.write(cv2.convertScaleAbs(mask, alpha=255.).tobytes())
        hands = np.zeros_like(mask, dtype='u1') if hand_mask is None else cv2.convertScaleAbs(hand_mask, alpha=255.)
        self.hands.write(hands.tobytes())
        self.framebuffer.use()
        self.framebuffer.clear(0.,0.,0.,0.,depth=1.)
        self.context.viewport = (0,0,width,height)
        self.context.enable(self.gl.DEPTH_TEST)
        self.context.disable(self.gl.CULL_FACE | self.gl.BLEND)
        self.fabric.use(0);self.mask.use(1);self.hands.use(2)
        span = max(20., float(np.linalg.norm(right-left)))
        self.program['viewport'] = (width,height)
        self.program['shoulder_center'] = tuple((left+right)*.5)
        self.program['shoulder_axis'] = tuple((right-left)/span)
        self.program['span'] = span
        self.program['fit'] = (profile.neck_width,profile.neck_rise,profile.neck_offset,profile.shoulder_lift)
        self.program['face_box'] = tuple(face_box) if face_box is not None else (0.,0.,0.,0.)
        self.program['torso'] = (profile.torso_width,profile.length)
        self.program['elapsed'] = float(elapsed)
        self.program['direction'] = float(direction)
        self.vao.render()
        image = np.frombuffer(self.framebuffer.read(components=4,alignment=1),np.uint8).reshape(height,width,4)
        return np.ascontiguousarray(image[::-1])

    def bend(self,base,wearer,mask,portal,progress):
        height,width=mask.shape
        self.resize((width,height))
        self.base_image.write(np.ascontiguousarray(base).tobytes())
        self.wearer_image.write(np.ascontiguousarray(wearer).tobytes())
        self.mask.write(cv2.convertScaleAbs(mask,alpha=255.).tobytes())
        self.framebuffer.use()
        self.context.viewport=(0,0,width,height)
        self.context.disable(self.gl.DEPTH_TEST | self.gl.BLEND | self.gl.CULL_FACE)
        self.base_image.use(0);self.wearer_image.use(1);self.mask.use(2)
        self.bend_program['viewport']=(width,height)
        self.bend_program['body_box']=tuple(portal.box)
        self.bend_program['region']=tuple(portal.warp_region)
        self.bend_program['portal_center']=tuple(portal.center)
        self.bend_program['progress']=float(progress)
        self.bend_program['direction']=float(portal.direction)
        self.bend_vao.render(vertices=3)
        data=self.framebuffer.read(components=3,alignment=1)
        return np.ascontiguousarray(np.frombuffer(data,np.uint8).reshape(height,width,3)[::-1])


def get_renderer():
    if not hasattr(_local,'renderer'):
        _local.renderer = CloakMeshRenderer()
    return _local.renderer


def release_renderer():
    if hasattr(_local,'renderer'):
        _local.renderer.close()
        del _local.renderer
